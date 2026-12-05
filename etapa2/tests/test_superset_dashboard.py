"""E2-9: dashboard Superset sobre analitica (MA-5).

La prueba estructural corre en el host. La de datos exige la pila
(``E2_INFRA=1``, ``scripts/etapa2-test``) y el fixture ya publicado
(``test_indicadores`` corre antes por orden de nombre).
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ETAPA2 = TESTS.parent
RAIZ = ETAPA2.parent
SUPERSET_DIR = ETAPA2 / "superset"
if str(ETAPA2) not in sys.path:
    sys.path.insert(0, str(ETAPA2))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

_INFRA = os.environ.get("E2_INFRA") == "1"
_SUPERSET = "http://superset:8088"
_PROHIBIDO = ("postgresql://", "postgres://", "jdbc:postgresql", "medicitas_app")


def _cargar():
    ruta = SUPERSET_DIR / "crear_dashboard.py"
    spec = importlib.util.spec_from_file_location("crear_dashboard", ruta)
    if spec is None or spec.loader is None:
        raise AssertionError(f"no se puede cargar {ruta}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _casi_igual(esperado, obtenido) -> bool:
    if esperado is None:
        return obtenido is None
    if obtenido is None:
        return False
    return abs(float(esperado) - float(obtenido)) < 1e-9


class DashboardEstructura(unittest.TestCase):
    """Req: E2-9 — artefactos sin OLTP; datasets Hive/analitica."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _cargar()

    def test_E2_9_dashboard_sin_oltp_y_con_datasets_analitica(self):
        mod = self.mod
        artefactos = list(SUPERSET_DIR.rglob("*.py")) + list(SUPERSET_DIR.rglob("*.sh"))
        artefactos += list((SUPERSET_DIR / "assets").rglob("*"))
        for ruta in artefactos:
            if not ruta.is_file():
                continue
            texto = ruta.read_text(encoding="utf-8").lower()
            for marca in _PROHIBIDO:
                self.assertNotIn(marca, texto, f"{ruta.name} contiene {marca}")

        self.assertEqual(mod.NOMBRE_DB, "analitica")
        self.assertEqual(
            set(mod.FISICOS),
            {
                "hecho_cita",
                "dim_clinica",
                "dim_servicio",
                "dim_profesional",
                "dim_fecha",
                "ultima_carga",
            },
        )
        self.assertEqual(
            set(mod.FISICOS_CON_CLINICA),
            {"hecho_cita", "dim_clinica", "dim_servicio", "dim_profesional"},
        )
        self.assertEqual(set(mod.VIRTUALES), {"a", "b", "c", "d", "ultima"})
        for letra, sql in mod.VIRTUALES.items():
            self.assertIn("analitica.", sql, letra)
            self.assertIn("clinica_id", sql, letra)
            self.assertNotIn("${", sql, letra)
            self.assertNotIn("clinica-", sql, letra)
            self.assertNotIn("2026", sql, letra)
            # La única condición es la barrera de publicación: clínica y
            # periodo los filtra el gráfico, no el dataset.
            self.assertIn("estado_publicacion", sql.lower(), letra)
            self.assertIn("estado = 'completo'", sql.lower(), letra)
            self.assertNotIn("identificador =", sql.lower(), letra)
            self.assertNotIn("anio =", sql.lower(), letra)
            self.assertNotIn("mes =", sql.lower(), letra)

        self.assertNotIn("reprogramada", mod.VIRTUALES["c"].lower())
        self.assertIn("<> 'reprogramada'", mod.VIRTUALES["d"])
        for letra in ("b", "c", "d"):
            self.assertIn("NULL", mod.METRICAS[letra]["sql"])
        self.assertIn("ausentes", mod.METRICAS["b"]["sql"])
        self.assertIn("atendidas", mod.METRICAS["b"]["sql"])
        self.assertNotIn("reprogramada", mod.METRICAS["c"]["sql"])
        for estado in ("reservadas", "atendidas", "ausentes", "canceladas"):
            self.assertIn(estado, mod.METRICAS["c"]["sql"])
        self.assertIn("sum_horas", mod.METRICAS["d"]["sql"])
        self.assertIn("n_citas", mod.METRICAS["d"]["sql"])
        self.assertEqual(mod.FILTROS, ("clinica_id", "anio", "mes"))
        self.assertIn("CHART-ultima", mod.FILTROS_PERIODO_EXCLUYEN)

        bootstrap = (SUPERSET_DIR / "bootstrap.sh").read_text(encoding="utf-8")
        dockerfile = (SUPERSET_DIR / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("crear_dashboard.py", bootstrap)
        self.assertIn("crear_dashboard.py", dockerfile)


def _filas_chart(payload) -> list[dict]:
    resultado = payload.get("result") or []
    if not resultado:
        raise AssertionError(payload)
    bloque = resultado[0]
    if bloque.get("error"):
        raise AssertionError(bloque["error"])
    datos = bloque.get("data")
    if not isinstance(datos, list):
        raise AssertionError(payload)
    return datos


class _Api:
    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())

    def json(self, method: str, url: str, payload: dict | None = None, token: str | None = None, csrf: str | None = None):
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Accept": "application/json", "Referer": _SUPERSET}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if csrf:
            headers["X-CSRFToken"] = csrf
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=300) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw.decode() or "null")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(raw) if raw else raw
            except json.JSONDecodeError:
                parsed = raw
            return exc.code, parsed


@unittest.skipUnless(_INFRA, "omitido: E2_INFRA (scripts/etapa2-test)")
class DashboardDatos(unittest.TestCase):
    """Req: E2-9 — gráficos de clinica-norte 2026-10 contra esperado.json."""

    def test_E2_9_dashboard_datos_concuerdan_con_esperado(self):
        import oraculo as o
        from jobs.indicadores import agregar

        mod = _cargar()
        usuario = os.environ.get("SUPERSET_ADMIN_USERNAME", "admin")
        clave = os.environ.get("SUPERSET_ADMIN_PASSWORD", "admin")
        api = _Api()
        estado, sesion = api.json(
            "POST",
            f"{_SUPERSET}/api/v1/security/login",
            {"username": usuario, "password": clave, "provider": "db", "refresh": True},
        )
        self.assertEqual(estado, 200, sesion)
        token = sesion["access_token"]
        estado, csrf = api.json("GET", f"{_SUPERSET}/api/v1/security/csrf_token/", token=token)
        self.assertEqual(estado, 200, csrf)
        csrf_token = csrf.get("result")

        estado, listado = api.json("GET", f"{_SUPERSET}/api/v1/chart/?q=(page:0,page_size:100)", token=token)
        self.assertEqual(estado, 200, listado)
        por_nombre = {fila["slice_name"]: fila for fila in listado.get("result", [])}
        bloque = next(
            b for b in o.esperado()["indicadores"] if b["clinica"] == "clinica-norte" and b["mes"] == "2026-10"
        )

        def filas(letra: str) -> list[dict]:
            nombre = mod.GRAFICOS[letra]
            self.assertIn(nombre, por_nombre, list(por_nombre))
            fila = por_nombre[nombre]
            if "params" not in fila:
                codigo, detalle = api.json("GET", f"{_SUPERSET}/api/v1/chart/{fila['id']}", token=token)
                self.assertEqual(codigo, 200, detalle)
                fila = detalle["result"]
            params = fila["params"]
            if isinstance(params, str):
                params = json.loads(params)
            consulta = {
                "filters": [
                    {"col": "clinica_id", "op": "==", "val": "clinica-norte"},
                    {"col": "anio", "op": "==", "val": 2026},
                    {"col": "mes", "op": "==", "val": 10},
                ],
                "extras": {"having": "", "where": ""},
                "applied_time_extras": {},
                "columns": list(params.get("groupby") or []),
                "metrics": params["metrics"],
                "orderby": [],
                "annotation_layers": [],
                "row_limit": 1000,
                "series_limit": 0,
                "order_desc": True,
                "url_params": {},
                "custom_params": {},
                "custom_form_data": {},
                "time_range": "No filter",
            }
            cuerpo = {
                "datasource": {"id": fila["datasource_id"], "type": "table"},
                "force": True,
                "queries": [consulta],
                "form_data": params,
                "result_format": "json",
                "result_type": "full",
            }
            ultimo = None
            for _ in range(4):
                codigo, payload = api.json(
                    "POST", f"{_SUPERSET}/api/v1/chart/data", cuerpo, token=token, csrf=csrf_token
                )
                ultimo = (codigo, payload)
                if codigo == 200:
                    return _filas_chart(payload)
            self.fail(f"gráfico {letra}: {ultimo}")

        self.assertEqual(agregar.agregar_conteo(filas("a")), bloque["conteo"])
        self.assertTrue(_casi_igual(bloque["ausentismo"], agregar.agregar_ausentismo(filas("b"))))
        self.assertTrue(_casi_igual(bloque["cancelacion"], agregar.agregar_cancelacion(filas("c"))))
        self.assertTrue(_casi_igual(bloque["anticipacion_horas"], agregar.agregar_anticipacion(filas("d"))))


if __name__ == "__main__":
    unittest.main()

"""E2-10: una cuenta de clínica no ve datos de otra en Superset (MA-7, CA7).

Exige la pila (``E2_INFRA=1``, ``scripts/etapa2-test``). En el host se omite.
"""
from __future__ import annotations

import json
import os
import unittest
import urllib.error
import urllib.request
from pathlib import Path

TESTS = Path(__file__).resolve().parent
RLS_DIR = TESTS.parent / "superset" / "rls"
_INFRA = os.environ.get("E2_INFRA") == "1"
_SUPERSET = "http://superset:8088"
_NORTE = "clinica-norte"
_SUR = "clinica-sur"
_ESTE = "clinica-este"
_TODAS = {_NORTE, _SUR, _ESTE}
_DASHBOARD = (
    "ind_conteo",
    "ind_ausentismo",
    "ind_cancelacion",
    "ind_anticipacion",
    "ind_ultima_carga",
)
_SIN_CLINICA = ("dim_fecha", "ultima_carga")
_SUMA = {
    "expressionType": "SQL",
    "sqlExpression": "SUM(reservada)",
    "label": "reservada",
    "hasCustomLabel": True,
}


def _credencial(sufijo: str) -> tuple[str, str]:
    usuario = os.environ.get(f"SUPERSET_CLINICA_{sufijo}_USERNAME") or f"clinica_{sufijo.lower()}"
    clave = os.environ.get(f"SUPERSET_CLINICA_{sufijo}_PASSWORD") or usuario
    return usuario, clave


def _reglas() -> list[dict]:
    archivos = sorted(RLS_DIR.glob("*.json"))
    if len(archivos) < 3:
        raise AssertionError(f"se esperaban al menos 3 json de RLS, hay {len(archivos)}")
    return [json.loads(ruta.read_text(encoding="utf-8")) for ruta in archivos]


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


def _login(api: _Api, usuario: str, clave: str) -> tuple[str, str]:
    estado, sesion = api.json(
        "POST",
        f"{_SUPERSET}/api/v1/security/login",
        {"username": usuario, "password": clave, "provider": "db", "refresh": True},
    )
    if estado != 200:
        raise AssertionError(f"login {usuario}: {estado} {sesion}")
    token = sesion["access_token"]
    estado, csrf = api.json("GET", f"{_SUPERSET}/api/v1/security/csrf_token/", token=token)
    if estado != 200:
        raise AssertionError(csrf)
    return token, csrf["result"]


def _filas(payload) -> tuple[list[dict], dict]:
    resultado = payload.get("result") or []
    if not resultado:
        raise AssertionError(payload)
    bloque = resultado[0]
    if bloque.get("error"):
        raise AssertionError(bloque["error"])
    datos = bloque.get("data")
    if not isinstance(datos, list):
        raise AssertionError(payload)
    return datos, bloque


def _consultar(api: _Api, token: str, csrf: str, dataset_id: int, *, filters: list[dict], force: bool, url_params: dict | None = None):
    params = {
        "datasource": f"{dataset_id}__table",
        "viz_type": "table",
        "query_mode": "aggregate",
        "groupby": ["clinica_id"],
        "metrics": [_SUMA],
        "row_limit": 1000,
        "order_desc": True,
        "time_range": "No filter",
    }
    consulta = {
        "filters": filters,
        "extras": {"having": "", "where": ""},
        "applied_time_extras": {},
        "columns": ["clinica_id"],
        "metrics": [_SUMA],
        "orderby": [],
        "annotation_layers": [],
        "row_limit": 1000,
        "series_limit": 0,
        "order_desc": True,
        "url_params": url_params or {},
        "custom_params": {},
        "custom_form_data": {},
        "time_range": "No filter",
    }
    cuerpo = {
        "datasource": {"id": dataset_id, "type": "table"},
        "force": force,
        "queries": [consulta],
        "form_data": params,
        "result_format": "json",
        "result_type": "full",
    }
    ultimo = None
    for _ in range(3):
        codigo, payload = api.json("POST", f"{_SUPERSET}/api/v1/chart/data", cuerpo, token=token, csrf=csrf)
        ultimo = (codigo, payload)
        if codigo == 200 and not (payload.get("result") or [{}])[0].get("error"):
            return codigo, payload
        if codigo in (401, 403):
            return codigo, payload
    return ultimo


def _clinicas(filas: list[dict]) -> set[str]:
    if any("clinica_id" not in fila for fila in filas):
        raise AssertionError(filas[:3])
    return {fila["clinica_id"] for fila in filas}


@unittest.skipUnless(_INFRA, "omitido: E2_INFRA (scripts/etapa2-test)")
class AislamientoE210(unittest.TestCase):
    """Req: E2-10 — gráfico, dataset, parámetro, caché y 403."""

    @classmethod
    def setUpClass(cls):
        cls.api = _Api()
        admin_user = os.environ.get("SUPERSET_ADMIN_USERNAME", "admin")
        admin_pass = os.environ.get("SUPERSET_ADMIN_PASSWORD", "admin")
        cls.admin_token, cls.admin_csrf = _login(cls.api, admin_user, admin_pass)
        cls.norte_user, cls.norte_pass = _credencial("NORTE")
        cls.sur_user, cls.sur_pass = _credencial("SUR")
        cls.datasets = cls._datasets()
        cls.database_id = cls._database_id()
        cls.charts = cls._charts()

    @classmethod
    def _listar(cls, recurso: str) -> list[dict]:
        estado, cuerpo = cls.api.json(
            "GET",
            f"{_SUPERSET}/api/v1/{recurso}/?q=(page:0,page_size:100)",
            token=cls.admin_token,
        )
        if estado != 200:
            raise AssertionError(cuerpo)
        return cuerpo.get("result") or []

    @classmethod
    def _datasets(cls) -> dict[str, dict]:
        return {fila["table_name"]: fila for fila in cls._listar("dataset")}

    @classmethod
    def _database_id(cls) -> int:
        analitica = [fila for fila in cls._listar("database") if fila.get("database_name") == "analitica"]
        if len(analitica) != 1:
            raise AssertionError(analitica)
        return analitica[0]["id"]

    @classmethod
    def _charts(cls) -> list[dict]:
        return cls._listar("chart")

    def _id(self, nombre: str) -> int:
        self.assertIn(nombre, self.datasets, sorted(self.datasets))
        return self.datasets[nombre]["id"]

    def _norte(self, *, filters: list[dict] | None = None, force: bool = True, url_params: dict | None = None):
        token, csrf = _login(self.api, self.norte_user, self.norte_pass)
        codigo, payload = _consultar(
            self.api,
            token,
            csrf,
            self._id("ind_conteo"),
            filters=filters or [],
            force=force,
            url_params=url_params,
        )
        self.assertEqual(codigo, 200, payload)
        filas, bloque = _filas(payload)
        return _clinicas(filas), bloque

    def test_E2_10_grafico_solo_filas_de_la_clinica(self):
        reglas = _reglas()
        self.assertEqual(
            {r["rol"] for r in reglas},
            {"clinica_norte", "clinica_sur", "clinica_centro", "clinica_este"},
        )
        clinicas, _ = self._norte()
        self.assertEqual(clinicas, {_NORTE}, clinicas)

    def test_E2_10_consulta_dataset_solo_clinica(self):
        clinicas, _ = self._norte()
        self.assertEqual(clinicas, {_NORTE}, clinicas)
        token, csrf = _login(self.api, self.norte_user, self.norte_pass)
        for nombre in _SIN_CLINICA:
            codigo, payload = _consultar(
                self.api, token, csrf, self._id(nombre), filters=[], force=True
            )
            self.assertEqual(codigo, 403, (nombre, payload))

    def test_E2_10_parametro_manipulado_no_trae_otra_clinica(self):
        clinicas, _ = self._norte(
            filters=[{"col": "clinica_id", "op": "==", "val": _SUR}],
            url_params={"clinica": _SUR, "clinica_id": _SUR},
        )
        self.assertNotIn(_SUR, clinicas, clinicas)
        self.assertNotIn(_ESTE, clinicas, clinicas)
        self.assertEqual(clinicas, set(), clinicas)

    def test_E2_10_cache_no_entrega_datos_de_otra_clinica(self):
        for chart in self.charts:
            self.assertEqual(chart.get("cache_timeout"), -1, chart.get("slice_name"))
        for nombre in _DASHBOARD:
            estado, detalle = self.api.json(
                "GET", f"{_SUPERSET}/api/v1/dataset/{self._id(nombre)}", token=self.admin_token
            )
            self.assertEqual(estado, 200, detalle)
            self.assertEqual(detalle["result"].get("cache_timeout"), -1, nombre)

        def ver(usuario: str, clave: str) -> tuple[set[str], dict]:
            token, csrf = _login(self.api, usuario, clave)
            codigo, payload = _consultar(
                self.api, token, csrf, self._id("ind_conteo"), filters=[], force=False
            )
            self.assertEqual(codigo, 200, payload)
            filas, bloque = _filas(payload)
            self.assertFalse(bloque.get("is_cached"), bloque.get("cache_key"))
            timeout = bloque.get("cache_timeout")
            self.assertIn(timeout, (-1, None), timeout)
            return _clinicas(filas), bloque

        norte, _ = ver(self.norte_user, self.norte_pass)
        self.assertEqual(norte, {_NORTE}, norte)
        admin_user = os.environ.get("SUPERSET_ADMIN_USERNAME", "admin")
        admin_pass = os.environ.get("SUPERSET_ADMIN_PASSWORD", "admin")
        admin, _ = ver(admin_user, admin_pass)
        self.assertEqual(admin, _TODAS, admin)
        sur, _ = ver(self.sur_user, self.sur_pass)
        self.assertEqual(sur, {_SUR}, sur)
        norte_2, _ = ver(self.norte_user, self.norte_pass)
        self.assertEqual(norte_2, {_NORTE}, norte_2)

    def test_E2_10_editar_dataset_conexion_o_sql_lab_prohibido(self):
        token, csrf = _login(self.api, self.norte_user, self.norte_pass)
        dataset_id = self._id("ind_conteo")
        codigo, payload = self.api.json(
            "PUT",
            f"{_SUPERSET}/api/v1/dataset/{dataset_id}",
            {"description": "no"},
            token=token,
            csrf=csrf,
        )
        self.assertEqual(codigo, 403, payload)
        codigo, payload = self.api.json(
            "PUT",
            f"{_SUPERSET}/api/v1/database/{self.database_id}",
            {"database_name": "analitica"},
            token=token,
            csrf=csrf,
        )
        self.assertEqual(codigo, 403, payload)
        codigo, payload = self.api.json(
            "POST",
            f"{_SUPERSET}/api/v1/sqllab/execute/",
            {"database_id": self.database_id, "sql": "SELECT clinica_id FROM hecho_cita", "schema": "analitica"},
            token=token,
            csrf=csrf,
        )
        self.assertEqual(codigo, 403, payload)

        # I-04: Gamma conserva escritura de Chart/Dashboard si no se retira.
        for recurso, carga in (
            ("chart", {"slice_name": "no"}),
            ("dashboard", {"dashboard_title": "no"}),
        ):
            estado, listado = self.api.json(
                "GET",
                f"{_SUPERSET}/api/v1/{recurso}/?q=(page:0,page_size:1)",
                token=token,
            )
            self.assertEqual(estado, 200, listado)
            filas = listado.get("result") or listado.get("result", {}).get("data") or []
            if not filas:
                self.skipTest(f"sin {recurso} visible para probar escritura")
            identificador = filas[0]["id"]
            codigo, payload = self.api.json(
                "PUT",
                f"{_SUPERSET}/api/v1/{recurso}/{identificador}",
                carga,
                token=token,
                csrf=csrf,
            )
            self.assertEqual(codigo, 403, (recurso, payload))

    def test_E2_10_admin_ve_las_tres_clinicas(self):
        codigo, payload = _consultar(
            self.api,
            self.admin_token,
            self.admin_csrf,
            self._id("ind_conteo"),
            filters=[],
            force=True,
        )
        self.assertEqual(codigo, 200, payload)
        filas, _ = _filas(payload)
        self.assertEqual(_clinicas(filas), _TODAS)


if __name__ == "__main__":
    unittest.main()

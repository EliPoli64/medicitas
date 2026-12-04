"""Pruebas del extractor (E2-1, E2-2, E2-3, E0-1, E0-2, E0-4).

Corren sin Spark ni base de datos: prueban la lógica que decide qué se lee, qué
se escribe y cuándo se avanza el punto de control. La escritura física de
Parquet y el candado contra PostgreSQL se demuestran con la pila arriba
(``scripts/gate.sh`` con integración).

Ejecutar: python -m unittest discover -s etapa2/tests -v
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from jobs.comun import esquema, manifiesto, salida  # noqa: E402
from jobs.comun.volumenes import Rutas  # noqa: E402
from jobs.extraccion import candado, corte, lote, punto  # noqa: E402

T0 = datetime(2026, 11, 30, 10, 0, 0, tzinfo=timezone.utc)
C01 = "11111111-1111-1111-1111-111111111111"
C02 = "22222222-2222-2222-2222-222222222222"
C03 = "33333333-3333-3333-3333-333333333333"


def fila(cita_id: str, marca: datetime) -> dict:
    return {"cita_id": cita_id, "actualizado_en": marca}


def lote_completo(
    raiz: Path,
    estado: str = "completo",
    contenido: bytes = b"parquet",
    nombre: str = "20261130T100000123456Z",
) -> Path:
    """Lote mínimo en disco: un archivo y su manifiesto."""
    carpeta = raiz / nombre
    (carpeta / "citas").mkdir(parents=True, exist_ok=True)
    archivo = carpeta / "citas" / "part-00000.parquet"
    archivo.write_bytes(contenido)
    hasta = corte.Cursor(T0, candado_uuid())
    manifiesto.escribir(
        carpeta,
        lote.construir_manifiesto(
            nombre,
            None,
            hasta,
            {"citas": 1},
            {"citas/part-00000.parquet": manifiesto.sha256_archivo(archivo)},
        ),
    )
    if estado != "completo":
        datos = manifiesto.leer(carpeta)
        datos["estado"] = estado
        manifiesto.escribir(carpeta, datos)
    return carpeta


def candado_uuid() -> str:
    return "ffffffff-ffff-ffff-ffff-ffffffffffff"


class EsquemaDelContrato(unittest.TestCase):
    """E0-1 / E2-10: el SELECT explícito no copia datos clínicos."""

    def test_E0_1_las_cuatro_fuentes_cumplen_el_contrato(self):
        esquema.validar_todas()

    def test_E2_10_ninguna_columna_es_de_paciente_ni_de_nota(self):
        for fuente in esquema.FUENTES:
            texto = fuente.select().lower()
            for prohibida in ("paciente", "nota", "contacto", "identificacion", "telefono", "email"):
                self.assertNotIn(prohibida, texto, f"{fuente.nombre} lee «{prohibida}»")

    def test_E0_1_el_select_es_explicito_y_trae_version(self):
        sql = esquema.CITAS.select().lower()
        self.assertNotIn("*", sql)
        self.assertIn('"version" as "version"', sql)
        self.assertIn('as "cita_origen_id"', sql)

    def test_E2_1_la_ventana_ordena_por_marca_y_id(self):
        predicado = corte.predicado(None, corte.Cursor(T0, C03))
        sql = esquema.CITAS.select_ventana(predicado)
        self.assertIn('ORDER BY "actualizadoEn", "id"', sql)
        self.assertIn("WHERE", sql)

    def test_E2_10_un_lote_con_columnas_de_mas_falla(self):
        with self.assertRaises(esquema.EsquemaInvalido):
            esquema.validar_columnas("citas", esquema.columnas_exigidas("citas") + ("paciente_id",))

    def test_E0_1_una_fuente_desconocida_falla(self):
        with self.assertRaises(esquema.EsquemaInvalido):
            esquema.fuente("notas")


class CorteIncremental(unittest.TestCase):
    """E2-2: la ventana no pierde cambios ni repite registros."""

    def test_E2_2_predicado_con_y_sin_extremo_inferior(self):
        hasta = corte.Cursor(T0, candado_uuid())
        sin_desde = corte.predicado(None, hasta)
        self.assertIn('("actualizadoEn","id") <=', sin_desde)
        self.assertNotIn(">", sin_desde)
        con_desde = corte.predicado(corte.Cursor(T0 - timedelta(hours=1), C01), hasta)
        self.assertIn('("actualizadoEn","id") >', con_desde)
        self.assertIn(C01, con_desde)
        self.assertIn("::timestamptz", con_desde)

    def test_E2_2_empate_de_marca_no_pierde_la_segunda_fila(self):
        # Reprogramar deja original e hija con la misma marca: sin id, una se pierde.
        iguales = [fila(C01, T0), fila(C02, T0)]
        hasta = corte.Cursor(T0, candado_uuid())

        primera = corte.filas_de_ventana(iguales, None, hasta)[:1]
        self.assertEqual([f["cita_id"] for f in primera], [C01])

        resto = corte.filas_de_ventana(iguales, corte.siguiente(primera), hasta)
        self.assertEqual([f["cita_id"] for f in resto], [C02])

    def test_E2_2_un_reintento_no_repite_lo_ya_leido(self):
        leidas = [fila(C01, T0), fila(C02, T0 + timedelta(minutes=1))]
        hasta = corte.Cursor(T0 + timedelta(hours=1), candado_uuid())
        de_nuevo = corte.filas_de_ventana(leidas, corte.siguiente(leidas), hasta)
        self.assertEqual(de_nuevo, [])

    def test_E2_2_el_cursor_es_el_maximo_leido_no_el_pedido(self):
        leidas = [fila(C01, T0), fila(C03, T0 + timedelta(minutes=2))]
        self.assertEqual(corte.siguiente(leidas), corte.Cursor(T0 + timedelta(minutes=2), C03))

    def test_E2_2_ventana_invertida_falla(self):
        with self.assertRaises(corte.CorteInvalido):
            corte.validar_ventana(corte.Cursor(T0, C02), corte.Cursor(T0 - timedelta(days=1), C01))

    def test_E2_2_cursor_va_y_vuelve_por_json(self):
        original = corte.Cursor(T0, C01)
        self.assertEqual(corte.Cursor.desde_json(original.a_json()), original)
        self.assertIsNone(corte.Cursor.desde_json(None))
        self.assertTrue(original.a_json()["actualizadoEn"].endswith("+00:00"))

    def test_E2_2_un_cursor_sin_zona_falla(self):
        with self.assertRaises(corte.CorteInvalido):
            corte.Cursor(datetime(2026, 11, 30, 10, 0), C01)


class CandadoDeLectura(unittest.TestCase):
    """E2-2: el corte superior se toma dentro de la pausa de escrituras."""

    def test_E2_2_toma_share_y_suelta_al_salir(self):
        conexion = _ConexionFalsa(T0)
        with candado.CandadoCitas(conexion) as lectura:
            self.assertEqual(lectura.hasta, T0)
            self.assertFalse(conexion.autocommit)
            self.assertIn('LOCK TABLE "Cita"', conexion.ejecutados[0])
            self.assertIn('"Profesional"', conexion.ejecutados[0])
            self.assertIn('"Clinica"', conexion.ejecutados[0])
            self.assertIn("clock_timestamp", conexion.ejecutados[-1])
        self.assertEqual(conexion.rollbacks, 1)

    def test_E0_5_la_url_jdbc_y_las_credenciales_se_derivan_del_dsn(self):
        from jobs.comun.spark import credenciales, jdbc_url

        dsn = "postgres://medicitas_etl:s%40creta@db:5432/medicitas?sslmode=disable"
        self.assertEqual(jdbc_url(dsn), "jdbc:postgresql://db:5432/medicitas")
        self.assertEqual(credenciales(dsn), ("medicitas_etl", "s@creta"))


class CliDelExtractor(unittest.TestCase):
    """E0-4 / E2-2: ``--lote auto``, nombres seguros y ``--hasta`` acotado."""

    def test_E0_4_auto_deja_que_el_corte_elija_el_lote(self):
        from jobs.extraccion import extraer as extraer_mod

        self.assertIsNone(extraer_mod._nombre_lote(None))
        self.assertIsNone(extraer_mod._nombre_lote("auto"))
        self.assertIsNone(extraer_mod._nombre_lote("AUTO"))
        self.assertIsNone(extraer_mod._nombre_lote("  "))

    def test_E0_4_un_lote_explicito_se_respeta(self):
        from jobs.extraccion import extraer as extraer_mod

        self.assertEqual(
            extraer_mod._nombre_lote("20261130T100000Z-c05"),
            "20261130T100000Z-c05",
        )

    def test_E0_4_un_nombre_de_lote_no_puede_salir_de_lotes(self):
        from jobs.extraccion import extraer as extraer_mod

        for invalido in ("../fuera", "a/b", "con espacio", "-empieza-mal"):
            with self.subTest(invalido=invalido):
                with self.assertRaises(corte.CorteInvalido):
                    extraer_mod._nombre_lote(invalido)

    def test_E2_2_el_hasta_manual_se_acota_al_reloj_de_la_base(self):
        from jobs.extraccion import extraer as extraer_mod

        reloj = corte.Cursor(T0, candado_uuid())
        antes = corte.Cursor(T0 - timedelta(minutes=1), candado_uuid())
        self.assertEqual(extraer_mod.hasta_efectivo(antes, reloj), (antes, False))
        self.assertEqual(extraer_mod.hasta_efectivo(reloj, reloj), (reloj, False))

        futuro = corte.Cursor(T0 + timedelta(minutes=1), candado_uuid())
        hasta, acotado = extraer_mod.hasta_efectivo(futuro, reloj)
        self.assertEqual(hasta, reloj)
        self.assertTrue(acotado)

    def test_E2_2_los_extremos_iso_exigen_zona_y_el_hasta_incluye_todos_los_ids(self):
        from jobs.extraccion import extraer as extraer_mod

        with self.assertRaises(corte.CorteInvalido):
            extraer_mod._desde_iso("2026-11-30T10:00:00")
        with self.assertRaises(corte.CorteInvalido):
            extraer_mod._hasta_iso("2026-11-30T10:00:00")

        hasta = extraer_mod._hasta_iso("2026-11-30T10:00:00Z")
        self.assertEqual(hasta.cita_id, candado_uuid())
        self.assertEqual(hasta.actualizado_en, T0)


class ManifiestoDelLote(unittest.TestCase):
    """E0-2 / E2-3: un lote a medias no existe para el pipeline."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_E2_3_un_lote_completo_se_lee(self):
        carpeta = lote_completo(self.raiz)
        self.assertTrue(manifiesto.lote_listo(carpeta))
        self.assertEqual(manifiesto.verificar(carpeta)["loteId"], "20261130T100000123456Z")

    def test_E2_3_sin_manifiesto_no_es_lote(self):
        carpeta = self.raiz / "incompleto"
        (carpeta / "citas").mkdir(parents=True)
        (carpeta / "citas" / "part-00000.parquet").write_bytes(b"a medias")
        self.assertFalse(manifiesto.lote_listo(carpeta))
        with self.assertRaises(manifiesto.LoteIncompleto):
            manifiesto.leer(carpeta)

    def test_E2_3_estado_incompleto_no_cuenta(self):
        carpeta = lote_completo(self.raiz, estado="incompleto")
        self.assertFalse(manifiesto.lote_listo(carpeta))
        with self.assertRaises(manifiesto.LoteIncompleto):
            manifiesto.verificar(carpeta)

    def test_E2_3_un_lote_completo_no_se_pisa_por_accidente(self):
        from jobs.extraccion import extraer as extraer_mod

        carpeta = lote_completo(self.raiz / "lotes")
        rutas = Rutas(
            raw=self.raiz,
            warehouse=self.raiz / "warehouse",
            estado=self.raiz / "estado",
        )
        self.assertEqual(
            extraer_mod._lote_completo(rutas, carpeta.name)["loteId"], carpeta.name
        )
        with self.assertRaises(manifiesto.LoteIncompleto):
            lote.escribir_lote(
                rutas,
                carpeta.name,
                None,
                corte.Cursor(T0, candado_uuid()),
                {"citas": MagicMock()},
            )

    def test_E2_3_un_lote_pendiente_se_aplica_antes_de_extraer(self):
        from jobs.extraccion import extraer as extraer_mod

        carpeta = lote_completo(self.raiz / "lotes")
        rutas = Rutas(
            raw=self.raiz,
            warehouse=self.raiz / "warehouse",
            estado=self.raiz / "estado",
        )
        pendiente = extraer_mod._lote_pendiente(rutas)
        self.assertIsNotNone(pendiente)
        self.assertEqual(pendiente[0].name, carpeta.name)

        punto.escribir(
            rutas.punto_control,
            corte.Cursor(T0 + timedelta(minutes=1), candado_uuid()),
            "posterior",
        )
        self.assertIsNone(extraer_mod._lote_pendiente(rutas))

        rutas.estado.mkdir(parents=True, exist_ok=True)
        (rutas.estado / "lotes_aplicados.jsonl").write_text(
            json.dumps({"lote_id": carpeta.name}) + "\n", encoding="utf-8"
        )
        self.assertIsNone(extraer_mod._lote_pendiente(rutas))

    def test_E2_3_un_archivo_alterado_no_cuadra(self):
        carpeta = lote_completo(self.raiz)
        (carpeta / "citas" / "part-00000.parquet").write_bytes(b"otro contenido")
        with self.assertRaises(manifiesto.LoteIncompleto):
            manifiesto.verificar(carpeta)

    def test_E2_3_un_archivo_que_falta_no_cuadra(self):
        carpeta = lote_completo(self.raiz)
        (carpeta / "citas" / "part-00000.parquet").unlink()
        with self.assertRaises(manifiesto.LoteIncompleto):
            manifiesto.verificar(carpeta)

    def test_E2_3_solo_se_listan_lotes_listos(self):
        lote_completo(self.raiz, nombre="20261130T100000123456Z")
        lote_completo(self.raiz, estado="incompleto", nombre="20261130T110000123456Z")
        self.assertEqual(len(list(manifiesto.listar_listos(self.raiz))), 1)

    def test_E0_2_el_manifiesto_lleva_todos_los_campos_y_el_corte(self):
        datos = manifiesto.leer(lote_completo(self.raiz))
        self.assertEqual(set(datos), set(manifiesto.CAMPOS))
        self.assertIsNone(datos["corteDesde"])
        self.assertEqual(datos["corteHasta"]["citaId"], candado_uuid())
        self.assertEqual(datos["filas"], {"citas": 1})

    def test_E0_2_sin_campos_obligatorios_no_se_escribe(self):
        with self.assertRaises(manifiesto.LoteIncompleto):
            manifiesto.escribir(self.raiz / "x", {"loteId": "1"})

    def test_E2_3_el_id_del_lote_es_determinista(self):
        hasta = corte.Cursor(T0, candado_uuid())
        self.assertEqual(lote.id_lote(hasta), "20261130T100000000000Z")
        self.assertEqual(lote.id_lote(hasta), lote.id_lote(hasta))


class SesionPorDefecto(unittest.TestCase):
    """E2-3: sin sesión inyectada se crea vía ``spark_comun.sesion()``."""

    class _DetenidoTrasSesion(Exception):
        pass

    @patch("jobs.extraccion.extraer.candado.CandadoCitas")
    @patch("jobs.extraccion.extraer.candado.conexion_jdbc")
    @patch("jobs.extraccion.extraer.spark_comun.sesion")
    def test_E2_3_la_sesion_por_defecto_se_crea(self, mock_sesion, mock_conexion_jdbc, mock_candado_cls):
        from jobs.extraccion import extraer as extraer_mod

        centinela_spark = object()
        mock_sesion.return_value = centinela_spark
        mock_conexion = MagicMock()
        mock_conexion_jdbc.return_value = mock_conexion
        mock_candado_cls.side_effect = self._DetenidoTrasSesion

        # Rutas temporales: con las rutas reales el barrido de lotes
        # pendientes (I-01) puede devolver un lote del entorno antes de
        # crear la sesión, y la prueba dependería del estado compartido.
        with tempfile.TemporaryDirectory() as temporal:
            rutas = Rutas.desde_entorno(
                {
                    "ETL_RAW_DIR": str(Path(temporal) / "raw"),
                    "ETL_WAREHOUSE_DIR": str(Path(temporal) / "warehouse"),
                }
            )
            with self.assertRaises(self._DetenidoTrasSesion):
                extraer_mod.extraer(rutas, "postgres://u:p@h/d", sesion=None)

        mock_sesion.assert_called_once()
        mock_conexion_jdbc.assert_called_once_with(centinela_spark, "postgres://u:p@h/d")


class CliSalida(unittest.TestCase):
    """E0-4: una ventana inválida es rechazo de validación, no error de infra."""

    def test_E0_4_ventana_invalida_imprime_json_y_sale_con_2(self):
        from jobs.extraccion import extraer as extraer_mod

        salida_json = io.StringIO()
        with (
            patch.object(extraer_mod.Rutas, "desde_entorno", return_value=MagicMock()),
            patch.object(
                extraer_mod,
                "extraer",
                side_effect=corte.CorteInvalido("ventana invertida"),
            ),
            contextlib.redirect_stdout(salida_json),
        ):
            codigo = extraer_mod.main(
                ["--dsn", "postgres://u:p@h/d", "--desde", "2026-11-01T00:00:00Z"]
            )

        self.assertEqual(codigo, 2)
        linea = json.loads(salida_json.getvalue().strip())
        self.assertEqual(linea["estado"], "validacion")
        self.assertIn("ventana invertida", linea["detalle"])


class ExtraccionNoAvanza(unittest.TestCase):
    """E2-3: si el lote no verifica, el punto de control queda intacto."""

    def test_E2_3_no_avanza_si_el_manifiesto_no_verifica(self):
        from jobs.extraccion import extraer as extraer_mod

        candado_mock = MagicMock()
        candado_mock.__enter__.return_value.hasta = T0
        conexion = MagicMock()
        rutas = Rutas(raw=Path("/tmp/raw"), warehouse=Path("/tmp/wh"), estado=Path("/tmp/wh/_estado"))

        with (
            patch.object(extraer_mod.candado, "CandadoCitas", return_value=candado_mock),
            patch.object(extraer_mod.candado, "conexion_jdbc", return_value=conexion),
            patch.object(extraer_mod.spark_comun, "sesion", return_value=object()),
            patch.object(extraer_mod.spark_comun, "leer_jdbc", return_value=MagicMock()),
            patch.object(
                extraer_mod.lote,
                "escribir_lote",
                return_value={"filas": {"citas": 2}},
            ),
            patch.object(
                extraer_mod.manifiesto,
                "verificar",
                side_effect=manifiesto.LoteIncompleto("a medias"),
            ),
            patch.object(extraer_mod.punto, "avanzar") as avanzar,
        ):
            with self.assertRaises(manifiesto.LoteIncompleto):
                extraer_mod.extraer(
                    rutas, "postgres://u:p@h/d", nombre_lote="lote-1", sesion=object()
                )

        avanzar.assert_not_called()
        conexion.cerrar.assert_called_once()


@unittest.skipUnless(os.environ.get("E2_INFRA") == "1", "omitido: E2_INFRA (scripts/etapa2-test)")
class ExtraccionReal(unittest.TestCase):
    """Req: E2-3 — un lote real del OLTP, con manifiesto y checkpoint."""

    def test_E2_3_extraccion_real_escribe_lote_y_avanza_checkpoint(self):
        from jobs.comun.spark import sesion
        from jobs.extraccion import extraer as extraer_mod

        dsn = os.environ.get("ETL_DB_DSN", "")
        if not dsn:
            self.skipTest("falta ETL_DB_DSN")
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            rutas = Rutas(
                raw=raiz / "raw",
                warehouse=raiz / "wh",
                estado=raiz / "wh" / "_estado",
            )
            rutas.preparar()
            spark = sesion("extraccion-real-e2-3")
            try:
                resultado = extraer_mod.extraer(
                    rutas,
                    dsn,
                    desde=extraer_mod._desde_iso("2000-01-01T00:00:00Z"),
                    nombre_lote="auto",
                    sesion=spark,
                )
            finally:
                spark.stop()

            self.assertEqual(resultado.estado, "ok")
            self.assertGreaterEqual(resultado.leidas, 1)
            datos = manifiesto.verificar(rutas.lote(resultado.lote))
            self.assertEqual(datos["estado"], "completo")
            self.assertEqual(datos["loteId"], resultado.lote)
            self.assertGreaterEqual(datos["filas"]["citas"], 1)
            self.assertIsNotNone(punto.cursor(rutas.punto_control))


class PuntoDeControl(unittest.TestCase):
    """E2-2 / E2-3: avanza solo tras validar y nunca retrocede."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.ruta = self.raiz / "_estado" / "punto_control.json"

    def test_E2_2_sin_archivo_no_hay_cursor(self):
        self.assertIsNone(punto.leer(self.ruta))
        self.assertIsNone(punto.cursor(self.ruta))

    def test_E2_2_avanza_y_se_relee(self):
        self.assertTrue(punto.avanzar(self.ruta, corte.Cursor(T0, C01), "lote-1"))
        self.assertEqual(punto.cursor(self.ruta), corte.Cursor(T0, C01))

    def test_E2_2_no_retrocede(self):
        punto.avanzar(self.ruta, corte.Cursor(T0, C02), "lote-1")
        self.assertFalse(punto.avanzar(self.ruta, corte.Cursor(T0, C01), "lote-0"))
        self.assertEqual(punto.cursor(self.ruta), corte.Cursor(T0, C02))

    def test_E2_2_un_punto_control_ilegible_falla_en_voz_alta(self):
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text("{ esto no es json", encoding="utf-8")
        with self.assertRaises(punto.PuntoControlInvalido):
            punto.leer(self.ruta)


class SalidaDelJob(unittest.TestCase):
    """E0-4: una línea JSON con los contadores y códigos de salida claros."""

    def test_E0_4_una_sola_linea_con_los_contadores(self):
        linea = salida.Resultado(unidad="extraccion", lote="x", leidas=5, validas=5).linea()
        self.assertNotIn("\n", linea)
        datos = json.loads(linea)
        for campo in ("unidad", "lote", "leidas", "validas", "rechazadas", "aplicadas", "estado"):
            self.assertIn(campo, datos)
        self.assertEqual(datos["estado"], "ok")

    def test_E0_4_el_codigo_de_salida_distingue_validacion_de_infra(self):
        self.assertEqual(salida.Resultado(unidad="x").codigo(), salida.EXIT_OK)
        self.assertEqual(
            salida.error("x", "dato inválido", estado="validacion").codigo(), salida.EXIT_VALIDACION
        )
        self.assertEqual(salida.error("x", "sin spark").codigo(), salida.EXIT_INFRA)

    def test_E0_5_las_rutas_salen_del_entorno(self):
        rutas = Rutas.desde_entorno({"ETL_RAW_DIR": "/r", "ETL_WAREHOUSE_DIR": "/w"})
        self.assertEqual(rutas.lotes, Path("/r/lotes"))
        self.assertEqual(rutas.punto_control, Path("/w/_estado/punto_control.json"))
        self.assertEqual(rutas.lote("abc"), Path("/r/lotes/abc"))

    def test_E0_5_por_defecto_estado_cuelga_del_warehouse(self):
        rutas = Rutas.desde_entorno({})
        self.assertEqual(rutas.estado, rutas.warehouse / "_estado")


class _CursorFalso:
    def __init__(self, conexion):
        self._conexion = conexion
        self._sql = ""

    def execute(self, sql):
        self._sql = sql
        self._conexion.ejecutados.append(sql)

    def fetchone(self):
        return (self._conexion.ahora,) if "clock_timestamp" in self._sql else None

    def close(self):
        pass


class _ConexionFalsa:
    def __init__(self, ahora):
        self.ahora = ahora
        self.autocommit = True
        self.ejecutados: list[str] = []
        self.rollbacks = 0

    def cursor(self):
        return _CursorFalso(self)

    def rollback(self):
        self.rollbacks += 1


if __name__ == "__main__":
    unittest.main()

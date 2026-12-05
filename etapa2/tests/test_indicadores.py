"""E2-9: cuatro indicadores Spark SQL contra esperado.json."""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ETAPA2 = TESTS.parent
if str(ETAPA2) not in sys.path:
    sys.path.insert(0, str(ETAPA2))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import oraculo as o

_PYSPARK = None
try:
    import pyspark

    _PYSPARK = pyspark.__version__
except ImportError:
    pass

import platform

_JAVA = shutil.which("java")
_SPARK_RUNTIME = False
if _PYSPARK and _JAVA:
    from jobs.comun.spark import runtime_listo

    # En Windows el host no es el runtime: Spark va en Docker (MA-1).
    _SPARK_RUNTIME = runtime_listo() and platform.system() != "Windows"

_MOTIVO_SKIP = []
if platform.system() == "Windows":
    _MOTIVO_SKIP.append("Spark de Etapa 2 corre en Docker, no en el host Windows")
elif _PYSPARK is None:
    _MOTIVO_SKIP.append("pyspark no instalado")
elif not _JAVA:
    _MOTIVO_SKIP.append("Java no disponible")
elif not _SPARK_RUNTIME:
    _MOTIVO_SKIP.append("runtime Spark no listo (usar scripts/etapa2-test.sh)")

ESPERADO = o.esperado()


def _casi_igual(esperado, obtenido, lugares: int = 9) -> bool:
    if esperado is None:
        return obtenido is None
    if obtenido is None:
        return False
    return abs(float(esperado) - float(obtenido)) < 10 ** (-lugares)


@unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP)}")
class IndicadoresSpark(unittest.TestCase):
    """Req: E2-9 — PySpark local, TZ CR, tablas E0-3 desde oráculo."""

    @classmethod
    def setUpClass(cls):
        from jobs.comun.spark import sesion_prueba
        from jobs.indicadores.fixture import publicar_control

        cls.spark = sesion_prueba()
        publicar_control(cls.spark)

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def _filas(self, letra: str, clinica: str, mes: str):
        from jobs.indicadores import agregar, consultas

        return agregar.filas_a_dicts(consultas.ejecutar(self.spark, letra, clinica, mes))

    def test_E2_9_spark_concuerda_con_esperado_por_clinica_mes(self):
        from jobs.indicadores import agregar

        for bloque in ESPERADO["indicadores"]:
            clinica = bloque["clinica"]
            mes = bloque["mes"]
            conteo = agregar.agregar_conteo(self._filas("a", clinica, mes))
            self.assertEqual(conteo, bloque["conteo"], (clinica, mes))

            aus = agregar.agregar_ausentismo(self._filas("b", clinica, mes))
            can = agregar.agregar_cancelacion(self._filas("c", clinica, mes))
            ant = agregar.agregar_anticipacion(self._filas("d", clinica, mes))

            self.assertTrue(_casi_igual(bloque["ausentismo"], aus), (clinica, mes, "ausentismo"))
            self.assertTrue(_casi_igual(bloque["cancelacion"], can), (clinica, mes, "cancelacion"))
            self.assertTrue(_casi_igual(bloque["anticipacion_horas"], ant), (clinica, mes, "anticipacion"))

    def test_E2_9_denominador_cero_es_null_no_cero(self):
        from jobs.indicadores import agregar

        este_oct = agregar.agregar_ausentismo(self._filas("b", "clinica-este", "2026-10"))
        self.assertIsNone(este_oct)
        self.assertIsNone(agregar.agregar_cancelacion(self._filas("c", "clinica-este", "2026-10")))
        self.assertIsNone(agregar.agregar_anticipacion(self._filas("d", "clinica-este", "2026-10")))

    def test_E2_9_periodo_vacio_clinica_sur_2026_11(self):
        from jobs.indicadores import agregar

        vacio = agregar.agregar_conteo(self._filas("a", "clinica-sur", "2026-11"))
        self.assertEqual(sum(vacio.values()), 0)
        self.assertIsNone(agregar.agregar_ausentismo(self._filas("b", "clinica-sur", "2026-11")))


@unittest.skipUnless(os.environ.get("E2_INFRA") == "1", "omitido: E2_INFRA (scripts/etapa2-test)")
class FixtureMetastoreE27(unittest.TestCase):
    """Req: E2-7 — fixture materializado en Metastore y conciliación por catálogo."""

    def test_E2_7_fixture_en_metastore_en_sesion_nueva(self):
        from jobs.comun.spark import sesion_desde_warehouse
        from jobs.comun.volumenes import Rutas
        from jobs.indicadores import publicar_fixture
        from jobs.indicadores import agregar, consultas

        rutas = Rutas.desde_entorno()
        hechos_oraculo = len(o.procesar()["hechos"])

        spark_pub = sesion_desde_warehouse(rutas.warehouse, app="publicar-fixture")
        try:
            publicar_fixture.publicar(spark_pub, rutas)
        finally:
            spark_pub.stop()

        spark = sesion_desde_warehouse(rutas.warehouse, app="e2-7-sesion-1")
        try:
            fila = spark.sql("SELECT COUNT(*) AS n FROM analitica.hecho_cita").collect()[0]
            self.assertEqual(int(fila.n), hechos_oraculo)
        finally:
            spark.stop()

        spark2 = sesion_desde_warehouse(rutas.warehouse, app="e2-7-sesion-2")
        try:
            spark2.sql("USE analitica")

            def filas(letra: str, clinica: str, mes: str):
                return agregar.filas_a_dicts(consultas.ejecutar(spark2, letra, clinica, mes))

            for bloque in ESPERADO["indicadores"]:
                clinica = bloque["clinica"]
                mes = bloque["mes"]
                self.assertEqual(agregar.agregar_conteo(filas("a", clinica, mes)), bloque["conteo"], (clinica, mes))
                self.assertTrue(
                    _casi_igual(bloque["ausentismo"], agregar.agregar_ausentismo(filas("b", clinica, mes))),
                    (clinica, mes, "ausentismo"),
                )
                self.assertTrue(
                    _casi_igual(bloque["cancelacion"], agregar.agregar_cancelacion(filas("c", clinica, mes))),
                    (clinica, mes, "cancelacion"),
                )
                self.assertTrue(
                    _casi_igual(bloque["anticipacion_horas"], agregar.agregar_anticipacion(filas("d", clinica, mes))),
                    (clinica, mes, "anticipacion"),
                )
        finally:
            spark2.stop()


@unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP)}")
class VerificarLeeWarehouseReal(unittest.TestCase):
    """Req: E2-9/CA6 — verificar --warehouse concilia el catálogo, no el oráculo."""

    def _conciliar(self, warehouse: Path) -> int:
        from jobs.indicadores import verificar

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                verificar.main(
                    [
                        "--warehouse",
                        str(warehouse),
                        "--esperado",
                        str(ETAPA2 / "control" / "esperado.json"),
                    ]
                )
        return ctx.exception.code

    def test_E2_9_verificar_lee_el_warehouse_y_no_el_oraculo(self):
        import test_procesar as proc

        from jobs.catalogo import registrar
        from jobs.comun import spark as spark_comun
        from jobs.comun.volumenes import Rutas
        from jobs.publicacion import publicar
        from jobs.transformacion import procesar

        with tempfile.TemporaryDirectory(dir=ETAPA2) as temporal:
            raiz = Path(temporal)
            rutas = Rutas(
                raw=raiz / "raw", warehouse=raiz / "warehouse", estado=raiz / "estado"
            )
            datos = spark_comun.sesion_prueba("verificar-datos")
            try:
                historico, incremental = proc._escribir_dos_lotes(datos, rutas)
                procesar.procesar_lote(historico, rutas, datos)
                publicar.publicar_lote(historico, rutas, datos)
            finally:
                datos.stop()

            # Catálogo local Derby: sin esto la sesión caería al Metastore
            # compartido (misma precaución que test_catalogo).
            entorno = {
                "ETL_METASTORE_DIR": str(raiz / "metastore"),
                "HIVE_METASTORE_URI": "",
            }
            with unittest.mock.patch.dict(os.environ, entorno):
                catalogo = spark_comun.sesion_desde_warehouse(
                    rutas.warehouse, "verificar-catalogo"
                )
                try:
                    registrar.registrar(rutas, catalogo)
                finally:
                    catalogo.stop()

                # Solo el histórico publicado: al control le falta el
                # incremental, así que conciliar el warehouse real debe
                # discrepar. Si verificar cayera a las vistas del oráculo,
                # devolvería ok (el falso positivo de la revisión crítica).
                self.assertEqual(self._conciliar(rutas.warehouse), 2)

                datos2 = spark_comun.sesion_prueba("verificar-datos-2")
                try:
                    procesar.procesar_lote(incremental, rutas, datos2)
                    publicar.publicar_lote(incremental, rutas, datos2)
                finally:
                    datos2.stop()

                self.assertEqual(self._conciliar(rutas.warehouse), 0)


@unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP)}")
class PublicarFixtureProtegido(unittest.TestCase):
    """Req: E2-11 — publicar_fixture es ayuda de pruebas, no un paso operativo."""

    def test_E2_11_publicar_fixture_sin_bandera_de_pruebas_se_rechaza(self):
        from jobs.indicadores import publicar_fixture

        with tempfile.TemporaryDirectory(dir=ETAPA2) as temporal:
            raiz = Path(temporal)
            # Todo a temporal: ni el warehouse ni el Metastore compartidos
            # deben enterarse de esta corrida.
            entorno = {
                "E2_SOLO_PRUEBAS": "",
                # El discover corre con E2_INFRA=1: hay que neutralizarla
                # también o la guarda acepta la publicación por ambiente.
                "E2_INFRA": "",
                "ETL_RAW_DIR": str(raiz / "raw"),
                "ETL_WAREHOUSE_DIR": str(raiz / "warehouse"),
                "ETL_ESTADO_DIR": str(raiz / "estado"),
                "ETL_METASTORE_DIR": str(raiz / "metastore"),
                "HIVE_METASTORE_URI": "",
            }
            with unittest.mock.patch.dict(os.environ, entorno):
                with contextlib.redirect_stdout(io.StringIO()) as capturada:
                    with self.assertRaises(SystemExit) as ctx:
                        publicar_fixture.main()
        self.assertEqual(ctx.exception.code, 3)
        self.assertIn("E2_SOLO_PRUEBAS", capturada.getvalue())


class VerificadorCli(unittest.TestCase):
    """CLI: concilia con --warehouse; sin él se rechaza (m-02)."""

    @unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP) or 'ok'}")
    def test_E2_9_verificar_cli_exitoso(self):
        from jobs.indicadores import publicar_fixture, verificar

        with tempfile.TemporaryDirectory(dir=ETAPA2) as temporal:
            raiz = Path(temporal)
            entorno = {
                "E2_SOLO_PRUEBAS": "1",
                "ETL_RAW_DIR": str(raiz / "raw"),
                "ETL_WAREHOUSE_DIR": str(raiz / "warehouse"),
                "ETL_ESTADO_DIR": str(raiz / "estado"),
                "ETL_METASTORE_DIR": str(raiz / "metastore"),
                "HIVE_METASTORE_URI": "",
            }
            with unittest.mock.patch.dict(os.environ, entorno):
                with self.assertRaises(SystemExit) as publicacion:
                    publicar_fixture.main()
                self.assertEqual(publicacion.exception.code, 0)
                with self.assertRaises(SystemExit) as ex:
                    verificar.main(
                        [
                            "--warehouse",
                            str(raiz / "warehouse"),
                            "--esperado",
                            str(ETAPA2 / "control" / "esperado.json"),
                        ]
                    )
        self.assertEqual(ex.exception.code, 0)

    @unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP) or 'ok'}")
    def test_E2_9_sin_warehouse_se_rechaza_sin_oraculo(self):
        from jobs.indicadores import verificar

        with contextlib.redirect_stdout(io.StringIO()) as capturada:
            with self.assertRaises(SystemExit) as ex:
                verificar.main(
                    ["--esperado", str(ETAPA2 / "control" / "esperado.json")]
                )
        self.assertEqual(ex.exception.code, 3)
        self.assertIn("--warehouse", capturada.getvalue())


@unittest.skipIf(_PYSPARK is None, "omitido: pyspark no instalado")
class VerificadorWarehouse(unittest.TestCase):
    """B-01: con --warehouse nunca se concilia contra las vistas del oráculo."""

    def test_E2_9_warehouse_sin_tablas_falla_y_no_cae_al_control(self):
        from jobs.indicadores import verificar

        falso = unittest.mock.MagicMock()
        falso.sql.side_effect = Exception("TABLE_OR_VIEW_NOT_FOUND: analitica.hecho_cita")
        with tempfile.TemporaryDirectory() as temporal:
            with unittest.mock.patch.object(
                verificar, "_spark_desde_warehouse", return_value=falso
            ), unittest.mock.patch(
                "shutil.which", return_value="/usr/bin/java"
            ), unittest.mock.patch(
                "jobs.comun.spark.hadoop_listo", return_value=True
            ), contextlib.redirect_stdout(io.StringIO()) as salida:
                with self.assertRaises(SystemExit) as fallo:
                    verificar.main(
                        [
                            "--warehouse",
                            temporal,
                            "--esperado",
                            str(ETAPA2 / "control" / "esperado.json"),
                        ]
                    )
        self.assertEqual(fallo.exception.code, 3)
        self.assertIn("no se concilia contra el oráculo", salida.getvalue())

    def test_E2_9_las_consultas_califican_analitica_contra_el_warehouse(self):
        from jobs.indicadores import consultas

        sql = consultas._calificar(consultas.cargar("a"), "analitica")
        self.assertIn("FROM analitica.hecho_cita", sql)
        self.assertIn("JOIN analitica.dim_clinica", sql)
        self.assertNotIn("FROM hecho_cita", sql)
        self.assertIn("FROM hecho_cita", consultas._calificar(consultas.cargar("a"), ""))


if __name__ == "__main__":
    unittest.main()
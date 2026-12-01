"""E2-9: cuatro indicadores Spark SQL contra esperado.json."""
from __future__ import annotations

import shutil
import sys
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


class VerificadorCli(unittest.TestCase):
    """CLI concilia el control cuando hay Java y pyspark."""

    @unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP) or 'ok'}")
    def test_E2_9_verificar_cli_exitoso(self):
        from jobs.indicadores import verificar

        with unittest.mock.patch("sys.argv", ["verificar", "--esperado", str(ETAPA2 / "control" / "esperado.json")]):
            try:
                verificar.main()
            except SystemExit as ex:
                self.assertEqual(ex.code, 0)


if __name__ == "__main__":
    unittest.main()
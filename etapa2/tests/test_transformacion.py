"""E2-5: validación de citas y cuarentena con PySpark (CR-1)."""
from __future__ import annotations

import platform
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ETAPA2 = TESTS.parent
if str(ETAPA2) not in sys.path:
    sys.path.insert(0, str(ETAPA2))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import oraculo as o

from jobs.comun import esquema
from jobs.comun.volumenes import Rutas

_PYSPARK = None
try:
    import pyspark

    _PYSPARK = pyspark.__version__
except ImportError:
    pass

_JAVA = shutil.which("java")
_SPARK_RUNTIME = False
if _PYSPARK and _JAVA:
    from jobs.comun.spark import runtime_listo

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


def _convertir(tipo: str, valor):
    if valor in (None, ""):
        return None
    if tipo == "timestamp":
        return datetime.fromisoformat(valor)
    if tipo == "bigint":
        return int(valor)
    if tipo == "boolean":
        return valor if isinstance(valor, bool) else valor.lower() == "true"
    return valor


def _dataFrame(spark, nombre: str, filas: list[dict]):
    tipadas = [
        {c.destino: _convertir(c.tipo, fila.get(c.destino)) for c in esquema.fuente(nombre).columnas}
        for fila in filas
    ]
    return spark.createDataFrame(tipadas, schema=esquema.schema_spark(nombre))


def _citas_control() -> list[dict]:
    filas = o.leer("citas_lote1.csv") + o.leer("citas_lote2.csv")
    for fila in filas:
        # El CSV es anterior a E0-1: estas columnas solo se completan en memoria.
        fila["fin"] = None
        fila["actualizado_en"] = fila["inicio"] or fila["creado_en"]
    return filas


def _profesionales_control() -> list[dict]:
    filas = o.leer("profesionales_lote1.csv")
    for fila in filas:
        fila["activo"] = True
    return filas


@unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP)}")
class ValidacionSpark(unittest.TestCase):
    """Req: E2-5 — esquema E0-1, precedencia y rechazo sin pérdida."""

    @classmethod
    def setUpClass(cls):
        from jobs.comun.spark import sesion_prueba

        cls.spark = sesion_prueba("medicitas-transformacion")

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_E2_5_rechazos_con_su_motivo(self):
        from jobs.transformacion import validacion

        citas = _dataFrame(self.spark, "citas", _citas_control())
        profesionales = _dataFrame(self.spark, "profesionales", _profesionales_control())
        validas, rechazadas = validacion.validar_citas(citas, profesionales)

        self.assertEqual(citas.count(), 27)
        self.assertEqual(validas.count(), 23)
        self.assertEqual(rechazadas.count(), 4)
        self.assertNotIn("motivo", validas.columns)
        self.assertEqual(rechazadas.columns, list(esquema.columnas_exigidas("citas")) + ["motivo"])
        rechazos = {f.cita_id: f.motivo for f in rechazadas.collect()}
        self.assertEqual(rechazos, o.esperado()["rechazos"])

        with tempfile.TemporaryDirectory(dir=ETAPA2) as temporal:
            raiz = Path(temporal)
            rutas = Rutas(raw=raiz / "raw", warehouse=raiz / "warehouse", estado=raiz / "_estado")
            ruta = validacion.escribir_cuarentena(rechazadas, rutas, "lote2")
            self.assertEqual(Path(ruta), rutas.estado / "cuarentena" / "lote2.parquet")

            guardadas = self.spark.read.parquet(ruta)
            self.assertEqual(guardadas.count(), 4)
            self.assertEqual(guardadas.columns, list(esquema.columnas_exigidas("citas")) + ["motivo"])
            persistidos = {f.cita_id: f.motivo for f in guardadas.collect()}
            self.assertEqual(persistidos, rechazos)

    def test_E2_5_fecha_invalida_y_servicio_inexistente(self):
        from jobs.transformacion import validacion

        base = o.leer("citas_lote1.csv")[0]
        filas = []
        for cita_id in ("sint_valida", "sint_creado_nulo", "sint_fin_anterior", "sint_servicio"):
            fila = dict(base, cita_id=cita_id, fin=None, actualizado_en=None)
            filas.append(fila)
        filas[1]["creado_en"] = None
        filas[2]["fin"] = "2026-10-05T07:59:00-06:00"
        filas[3]["servicio_id"] = "s-inexistente"
        servicios = [
            {
                "servicio_id": "s1",
                "clinica_id": "clinica-norte",
                "nombre": "Consulta general",
                "duracion_minutos": 30,
                "especialidad": "medicina-general",
            }
        ]

        validas, rechazadas = validacion.validar_citas(
            _dataFrame(self.spark, "citas", filas),
            _dataFrame(self.spark, "profesionales", _profesionales_control()),
            _dataFrame(self.spark, "servicios", servicios),
        )

        self.assertEqual([f.cita_id for f in validas.collect()], ["sint_valida"])
        self.assertEqual(
            {f.cita_id: f.motivo for f in rechazadas.collect()},
            {
                "sint_creado_nulo": "fecha_invalida",
                "sint_fin_anterior": "fecha_invalida",
                "sint_servicio": "servicio_inexistente",
            },
        )


if __name__ == "__main__":
    unittest.main()

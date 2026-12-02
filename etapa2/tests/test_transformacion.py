"""E2-5/E2-3/E2-7: validación, deduplicación y dimensiones (CR-1/CR-2/CR-3)."""
from __future__ import annotations

import hashlib
import platform
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime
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


def _citas_lote(nombre: str) -> list[dict]:
    filas = o.leer(nombre)
    for fila in filas:
        # El CSV es anterior a E0-1: estas columnas solo se completan en memoria.
        fila["fin"] = None
        fila["actualizado_en"] = fila["inicio"] or fila["creado_en"]
    return filas


def _citas_control() -> list[dict]:
    return _citas_lote("citas_lote1.csv") + _citas_lote("citas_lote2.csv")


def _validar_lote(spark, nombre: str):
    from jobs.transformacion import validacion

    citas = _dataFrame(spark, "citas", _citas_lote(nombre))
    profesionales = _dataFrame(spark, "profesionales", _profesionales_control())
    return validacion.validar_citas(citas, profesionales)[0]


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

    def test_E2_5_version_atrasada_no_revierte_el_estado(self):
        from jobs.transformacion import dedup

        esperado = o.esperado()
        primero = dedup.deduplicar(_validar_lote(self.spark, "citas_lote1.csv"))
        self.assertEqual(primero.vigentes.count(), 11)
        self.assertEqual(primero.duplicados.count(), 0)
        self.assertEqual(primero.obsoletas.count(), 0)

        publicados = primero.vigentes.select(
            "clinica_id",
            "cita_id",
            primero.vigentes["version"].alias("version_aplicada"),
        )
        segundo = dedup.deduplicar(
            _validar_lote(self.spark, "citas_lote2.csv"), publicados
        )
        self.assertEqual(segundo.vigentes.count(), 10)
        self.assertEqual(segundo.duplicados.count(), esperado["lotes"]["duplicados"])
        self.assertEqual(segundo.obsoletas.count(), esperado["lotes"]["obsoletas"])
        self.assertEqual(
            [(f.cita_id, f.version) for f in segundo.duplicados.collect()],
            [("c01", 2)],
        )
        self.assertEqual(
            [(f.cita_id, f.version) for f in segundo.obsoletas.collect()],
            [("c07", 1)],
        )
        for salida in (segundo.vigentes, segundo.duplicados, segundo.obsoletas):
            self.assertEqual(salida.columns, list(esquema.columnas_exigidas("citas")))

        estado = dedup.deduplicar(
            primero.vigentes.unionByName(segundo.vigentes)
        ).vigentes
        self.assertEqual(estado.count(), esperado["lotes"]["hechos"])
        self.assertEqual(
            estado.select("clinica_id", "cita_id").distinct().count(),
            esperado["lotes"]["hechos"],
        )
        hechos = {
            f.cita_id: (f.clinica_id, f.estado, f.version) for f in estado.collect()
        }
        self.assertEqual(
            hechos,
            {
                cita_id: (hecho["clinica"], hecho["estado"], hecho["version"])
                for cita_id, hecho in esperado["hechos"].items()
            },
        )

        base = _citas_lote("citas_lote1.csv")[0]
        sinteticas = [
            dict(base, cita_id="compartida", clinica_id=clinica_id)
            for clinica_id in ("clinica-norte", "clinica-sur")
        ]
        compuesto = dedup.deduplicar(_dataFrame(self.spark, "citas", sinteticas))
        self.assertEqual(
            {(f.clinica_id, f.cita_id) for f in compuesto.vigentes.collect()},
            {("clinica-norte", "compartida"), ("clinica-sur", "compartida")},
        )

    def test_E2_3_lote_repetido_no_duplica(self):
        from jobs.transformacion import dedup

        esperado = o.esperado()
        primero = dedup.deduplicar(_validar_lote(self.spark, "citas_lote1.csv"))
        publicados_lote1 = primero.vigentes.select(
            "clinica_id",
            "cita_id",
            primero.vigentes["version"].alias("version_aplicada"),
        )
        lote2 = _validar_lote(self.spark, "citas_lote2.csv")
        segundo = dedup.deduplicar(lote2, publicados_lote1)
        estado = dedup.deduplicar(
            primero.vigentes.unionByName(segundo.vigentes)
        ).vigentes

        with tempfile.TemporaryDirectory(dir=ETAPA2) as temporal:
            ruta = str(Path(temporal) / "versiones_publicadas.parquet")
            estado.select(
                "clinica_id",
                "cita_id",
                estado["version"].alias("version_aplicada"),
            ).write.parquet(ruta)
            publicados = self.spark.read.parquet(ruta)
            repetido = dedup.deduplicar(lote2, publicados)

            self.assertEqual(repetido.vigentes.count(), 0)
            self.assertEqual(repetido.duplicados.count(), esperado["lotes"]["duplicados"])
            self.assertEqual(repetido.obsoletas.count(), 11)
            self.assertEqual(
                [(f.cita_id, f.version) for f in repetido.duplicados.collect()],
                [("c01", 2)],
            )

            final = dedup.deduplicar(estado.unionByName(repetido.vigentes)).vigentes
            self.assertEqual(final.count(), esperado["lotes"]["hechos"])
            c07 = esperado["hechos"]["c07"]
            self.assertEqual(
                [
                    (f.clinica_id, f.estado, f.version)
                    for f in final.filter(final.cita_id == "c07").collect()
                ],
                [(c07["clinica"], c07["estado"], c07["version"])],
            )

    def test_E2_7_claves_estables_entre_reconstrucciones(self):
        from pyspark.sql.types import DateType, IntegerType

        from jobs.transformacion import dimensiones

        def sk_esperada(clinica_id, entidad_id):
            return hashlib.sha256(f"{clinica_id}|{entidad_id}".encode()).hexdigest()[:16]

        calendario = dimensiones.dim_fecha(self.spark)
        self.assertEqual(
            calendario.columns,
            ["fecha_sk", "fecha", "anio", "mes", "trimestre", "dia_semana", "es_fin_semana"],
        )
        self.assertEqual(calendario.schema["fecha_sk"].dataType, IntegerType())
        self.assertEqual(calendario.schema["fecha"].dataType, DateType())
        self.assertEqual(calendario.count(), 1461)
        self.assertEqual(calendario.orderBy("fecha_sk").first().fecha_sk, 20240101)
        self.assertEqual(calendario.orderBy(calendario.fecha_sk.desc()).first().fecha_sk, 20271231)
        claves_muestra = [20240101, 20240229, 20250705, 20271003, 20271231]
        muestras = calendario.filter(calendario.fecha_sk.isin(*claves_muestra)).orderBy("fecha_sk")
        self.assertEqual(
            [tuple(fila) for fila in muestras.collect()],
            [
                (20240101, date(2024, 1, 1), 2024, 1, 1, 1, False),
                (20240229, date(2024, 2, 29), 2024, 2, 1, 4, False),
                (20250705, date(2025, 7, 5), 2025, 7, 3, 6, True),
                (20271003, date(2027, 10, 3), 2027, 10, 4, 7, True),
                (20271231, date(2027, 12, 31), 2027, 12, 4, 5, False),
            ],
        )

        clinicas = _dataFrame(
            self.spark,
            "clinicas",
            [
                {
                    "clinica_id": "clinica-norte",
                    "identificador": "CN",
                    "nombre": "Clínica Norte",
                    "zona_horaria": "America/Costa_Rica",
                },
                {
                    "clinica_id": "clinica-sur",
                    "identificador": "CS",
                    "nombre": "Clínica Sur",
                    "zona_horaria": "America/Costa_Rica",
                },
            ],
        )
        servicios = _dataFrame(
            self.spark,
            "servicios",
            [
                {
                    "servicio_id": "s1",
                    "clinica_id": "clinica-norte",
                    "nombre": "Consulta general",
                    "duracion_minutos": 30,
                    "especialidad": "medicina-general",
                },
                {
                    "servicio_id": "s2",
                    "clinica_id": "clinica-norte",
                    "nombre": "Consulta especializada",
                    "duracion_minutos": 45,
                    "especialidad": "medicina-general",
                },
                {
                    "servicio_id": "s3",
                    "clinica_id": "clinica-sur",
                    "nombre": "Pediatría",
                    "duracion_minutos": 20,
                    "especialidad": "pediatria",
                },
            ],
        )

        dim_clinicas = dimensiones.dim_clinica(clinicas)
        clinicas_reconstruidas = dimensiones.dim_clinica(clinicas.unionByName(clinicas))
        self.assertEqual(dim_clinicas.columns, ["clinica_sk", "clinica_id", "identificador", "nombre"])
        self.assertEqual(dim_clinicas.count(), 2)
        self.assertEqual(dim_clinicas.select("clinica_id").distinct().count(), 2)
        self.assertEqual(
            {(f.clinica_id, f.clinica_sk) for f in dim_clinicas.collect()},
            {(cid, sk_esperada(cid, cid)) for cid in ("clinica-norte", "clinica-sur")},
        )
        self.assertEqual(
            [f.asDict() for f in dim_clinicas.orderBy("clinica_id").collect()],
            [f.asDict() for f in clinicas_reconstruidas.orderBy("clinica_id").collect()],
        )

        dim_servicios = dimensiones.dim_servicio(servicios)
        servicios_reconstruidos = dimensiones.dim_servicio(servicios.unionByName(servicios))
        self.assertEqual(
            dim_servicios.columns,
            ["servicio_sk", "servicio_id", "clinica_id", "nombre", "duracion_minutos", "especialidad"],
        )
        self.assertEqual(dim_servicios.count(), 3)
        self.assertEqual(dim_servicios.select("clinica_id", "servicio_id").distinct().count(), 3)
        self.assertEqual(
            {(f.clinica_id, f.servicio_id, f.servicio_sk) for f in dim_servicios.collect()},
            {
                (f.clinica_id, f.servicio_id, sk_esperada(f.clinica_id, f.servicio_id))
                for f in servicios.collect()
            },
        )
        self.assertEqual(
            [f.asDict() for f in dim_servicios.orderBy("clinica_id", "servicio_id").collect()],
            [f.asDict() for f in servicios_reconstruidos.orderBy("clinica_id", "servicio_id").collect()],
        )


if __name__ == "__main__":
    unittest.main()

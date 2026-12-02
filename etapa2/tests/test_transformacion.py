"""E2-5/E2-3/E2-7/E2-8: validación, dedup, dimensiones, SCD2 y hechos."""
from __future__ import annotations

import hashlib
import platform
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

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


def _profesionales_snapshots() -> list[dict]:
    filas = o.leer("profesionales_lote1.csv") + o.leer("profesionales_lote2.csv")
    for fila in filas:
        fila["activo"] = True
    return filas


def _micros(texto: str) -> int:
    return int(datetime.fromisoformat(texto).timestamp() * 1_000_000)


def _sk_esperada(clinica_id: str, entidad_id: str) -> str:
    return hashlib.sha256(f"{clinica_id}|{entidad_id}".encode()).hexdigest()[:16]


def _clinicas_control() -> list[dict]:
    return [
        {
            "clinica_id": clinica_id,
            "identificador": identificador,
            "nombre": nombre,
            "zona_horaria": "America/Costa_Rica",
        }
        for clinica_id, identificador, nombre in (
            ("clinica-norte", "clinica-norte", "Clínica Norte"),
            ("clinica-sur", "clinica-sur", "Clínica Sur"),
            ("clinica-este", "clinica-este", "Clínica Este"),
        )
    ]


def _servicios_control() -> list[dict]:
    return [
        {
            "servicio_id": servicio_id,
            "clinica_id": clinica_id,
            "nombre": f"Servicio {servicio_id}",
            "duracion_minutos": duracion,
            "especialidad": "medicina-general",
        }
        for clinica_id, servicio_id, duracion in (
            ("clinica-norte", "s1", 30),
            ("clinica-norte", "s2", 45),
            ("clinica-sur", "s1", 30),
            ("clinica-sur", "s3", 20),
            ("clinica-este", "s1", 30),
        )
    ]


def _dimensiones_control(spark):
    from jobs.transformacion import dimensiones, scd2

    clinicas = dimensiones.dim_clinica(
        _dataFrame(spark, "clinicas", _clinicas_control())
    )
    servicios = dimensiones.dim_servicio(
        _dataFrame(spark, "servicios", _servicios_control())
    )
    profesionales = scd2.construir_versiones(
        _dataFrame(spark, "profesionales", _profesionales_snapshots())
    )
    return clinicas, servicios, profesionales


def _hechos_control(spark):
    from jobs.transformacion import particiones, validacion

    citas = _dataFrame(spark, "citas", _citas_control())
    profesionales = _dataFrame(spark, "profesionales", _profesionales_snapshots())
    servicios = _dataFrame(spark, "servicios", _servicios_control())
    validas, _ = validacion.validar_citas(citas, profesionales, servicios)
    clinicas, dim_servicios, versiones = _dimensiones_control(spark)
    hechos = particiones.construir_hechos(validas, clinicas, dim_servicios, versiones)
    return hechos, clinicas, dim_servicios, versiones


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

    def test_E2_5_esquema_identidad_version_y_conflictos(self):
        from pyspark.sql import functions as F

        from jobs.transformacion import dedup, validacion

        base = _citas_lote("citas_lote1.csv")[0]
        profesionales = _dataFrame(
            self.spark, "profesionales", _profesionales_control()
        )
        with self.subTest("motivos y precedencia"):
            filas = [
                dict(base, cita_id=None),
                dict(base, cita_id="   ", version=0),
                dict(base, cita_id="version_cero", version=0),
                dict(base, cita_id="version_nula", version=None),
                dict(base, cita_id="clinica_blanca", clinica_id="   "),
                dict(base, cita_id="sint_valida"),
            ]
            validas, rechazadas = validacion.validar_citas(
                _dataFrame(self.spark, "citas", filas), profesionales
            )
            self.assertEqual([f.cita_id for f in validas.collect()], ["sint_valida"])
            self.assertEqual(
                {f.cita_id: f.motivo for f in rechazadas.collect()},
                {
                    None: "cita_invalida",
                    "   ": "cita_invalida",
                    "version_cero": "version_invalida",
                    "version_nula": "version_invalida",
                    "clinica_blanca": "clinica_vacia",
                },
            )

        with self.subTest("tipo incorrecto en citas"):
            incorrectas = _dataFrame(self.spark, "citas", [base]).withColumn(
                "version", F.col("version").cast("string")
            )
            with self.assertRaises(esquema.EsquemaInvalido):
                validacion.validar_citas(incorrectas, profesionales)

        with self.subTest("tipo incorrecto en snapshot"):
            incorrectos = profesionales.withColumn(
                "activo", F.col("activo").cast("string")
            )
            with self.assertRaises(esquema.EsquemaInvalido):
                validacion.validar_citas(
                    _dataFrame(self.spark, "citas", [base]), incorrectos
                )

        with self.subTest("misma version con contenido distinto en el lote"):
            conflicto = _dataFrame(
                self.spark,
                "citas",
                [base, dict(base, estado="atendida")],
            )
            with self.assertRaises(ValueError):
                dedup.deduplicar(conflicto)

        entrante = _dataFrame(self.spark, "citas", [base])
        publicado = entrante.select(
            "clinica_id",
            "cita_id",
            F.col("version").alias("version_aplicada"),
            "estado",
            "cita_origen_id",
            "creado_en",
            "inicio",
            "fin",
            "profesional_id",
            "servicio_id",
            "actualizado_en",
        )
        with self.subTest("misma version y contenido publicado es idempotente"):
            repetido = dedup.deduplicar(entrante, publicado)
            self.assertEqual(repetido.vigentes.count(), 0)
            self.assertEqual(repetido.obsoletas.count(), 1)

        with self.subTest("misma version publicada con contenido distinto"):
            contradictorio = publicado.withColumn(
                "cita_origen_id", F.lit("cita-anterior")
            )
            with self.assertRaises(ValueError):
                dedup.deduplicar(entrante, contradictorio)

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


@unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP)}")
class HechosSpark(unittest.TestCase):
    """Req: E2-8 — hecho final por cita y particiones de reproceso (CR-5)."""

    @classmethod
    def setUpClass(cls):
        from jobs.comun.spark import sesion_prueba

        cls.spark = sesion_prueba("medicitas-hechos")
        cls.hechos, cls.clinicas, cls.servicios, cls.versiones = _hechos_control(
            cls.spark
        )
        for datos in (cls.hechos, cls.clinicas, cls.servicios, cls.versiones):
            datos.cache()
        cls.hechos.count()

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_E2_8_un_hecho_por_cita_con_su_ultimo_estado(self):
        from pyspark.sql.types import DoubleType, IntegerType, LongType

        from jobs.transformacion import particiones

        esperado = o.esperado()["hechos"]
        self.assertEqual(
            self.spark.conf.get("spark.sql.session.timeZone"),
            "America/Costa_Rica",
        )
        self.assertEqual(
            self.hechos.columns,
            [
                "cita_sk",
                "cita_id",
                "clinica_id",
                "clinica_sk",
                "profesional_sk",
                "servicio_sk",
                "fecha_creacion_sk",
                "fecha_atencion_sk",
                "cita_origen_id",
                "estado",
                "version_aplicada",
                "creado_en",
                "inicio",
                "fin",
                "duracion_minutos",
                "horas_anticipacion",
                "anio",
                "mes",
            ],
        )
        self.assertEqual(self.hechos.schema["version_aplicada"].dataType, LongType())
        self.assertEqual(self.hechos.schema["horas_anticipacion"].dataType, DoubleType())
        self.assertEqual(self.hechos.schema["anio"].dataType, IntegerType())
        self.assertEqual(self.hechos.schema["mes"].dataType, IntegerType())

        filas = {f.cita_id: f for f in self.hechos.collect()}
        self.assertEqual(set(filas), set(esperado))
        self.assertEqual(len({(f.clinica_id, f.cita_id) for f in filas.values()}), 13)
        self.assertEqual(len({f.cita_sk for f in filas.values()}), 13)
        self.assertEqual(
            {
                cita_id: {
                    "clinica": f.clinica_id,
                    "mes": f"{f.anio:04d}-{f.mes:02d}",
                    "estado": f.estado,
                    "version": f.version_aplicada,
                }
                for cita_id, f in filas.items()
            },
            {
                cita_id: {
                    "clinica": h["clinica"],
                    "mes": h["mes"],
                    "estado": h["estado"],
                    "version": h["version"],
                }
                for cita_id, h in esperado.items()
            },
        )

        crudas = {
            f["cita_id"]: f
            for f in _citas_control()
            if f["cita_id"] in esperado
            and int(f["version"]) == esperado[f["cita_id"]]["version"]
        }
        duraciones = {
            (f["clinica_id"], f["servicio_id"]): f["duracion_minutos"]
            for f in _servicios_control()
        }
        zona = ZoneInfo("America/Costa_Rica")
        for cita_id, hecho in filas.items():
            cruda = crudas[cita_id]
            self.assertEqual(
                hecho.cita_sk, _sk_esperada(hecho.clinica_id, cita_id)
            )
            self.assertEqual(
                hecho.clinica_sk,
                _sk_esperada(hecho.clinica_id, hecho.clinica_id),
            )
            self.assertEqual(
                hecho.servicio_sk,
                _sk_esperada(hecho.clinica_id, cruda["servicio_id"]),
            )
            self.assertEqual(
                hecho.duracion_minutos,
                duraciones[(hecho.clinica_id, cruda["servicio_id"])],
            )
            self.assertEqual(
                hecho.fecha_creacion_sk,
                int(
                    datetime.fromisoformat(cruda["creado_en"])
                    .astimezone(zona)
                    .strftime("%Y%m%d")
                ),
            )
            self.assertEqual(
                hecho.fecha_atencion_sk,
                int(
                    datetime.fromisoformat(cruda["inicio"])
                    .astimezone(zona)
                    .strftime("%Y%m%d")
                ),
            )
        self.assertEqual(filas["c01"].horas_anticipacion, 96.0)
        self.assertEqual(filas["c05"].horas_anticipacion, 336.0)

        base = _citas_lote("citas_lote1.csv")[0]
        borde_utc = dict(
            base,
            cita_id="borde_utc",
            creado_en="2026-10-30T08:00:00-06:00",
            inicio="2026-11-01T05:30:00+00:00",
            actualizado_en="2026-11-01T05:30:00+00:00",
            version=1,
        )
        borde = particiones.construir_hechos(
            _dataFrame(self.spark, "citas", [borde_utc]),
            self.clinicas,
            self.servicios,
            self.versiones,
        ).first()
        self.assertEqual(
            (
                borde.fecha_creacion_sk,
                borde.fecha_atencion_sk,
                borde.anio,
                borde.mes,
                borde.horas_anticipacion,
            ),
            (20261030, 20261031, 2026, 10, 39.5),
        )

    def test_E2_8_reprogramar_conserva_la_original(self):
        from pyspark.sql import functions as F

        from jobs.transformacion import particiones

        filas = {
            f.cita_id: f
            for f in self.hechos.filter(
                self.hechos.cita_id.isin("c04", "c05", "c12", "c13")
            ).collect()
        }
        for original, hija in (("c04", "c05"), ("c12", "c13")):
            self.assertEqual(filas[original].estado, "reprogramada")
            self.assertEqual(filas[original].version_aplicada, 2)
            self.assertIsNone(filas[original].cita_origen_id)
            self.assertEqual(filas[hija].cita_origen_id, original)
            self.assertEqual(filas[hija].estado, "reservada")
            self.assertEqual(filas[hija].version_aplicada, 1)

        creados = {
            f.cita_id: f.creado
            for f in self.hechos.select(
                "cita_id", F.unix_micros("creado_en").alias("creado")
            ).collect()
        }
        for cita_id, instante in (
            ("c04", "2026-10-04T08:00:00-06:00"),
            ("c05", "2026-10-06T08:00:00-06:00"),
            ("c12", "2026-10-10T08:00:00-06:00"),
            ("c13", "2026-10-12T08:00:00-06:00"),
        ):
            self.assertEqual(creados[cita_id], _micros(instante))
        self.assertNotEqual(creados["c04"], creados["c05"])
        self.assertNotEqual(creados["c12"], creados["c13"])

        p2 = (
            self.versiones.filter(self.versiones.profesional_id == "p2")
            .orderBy("vigente_desde")
            .collect()
        )
        detalle = {
            f.cita_id: f
            for f in self.hechos.filter(self.hechos.cita_id.isin("c04", "c05"))
            .join(
                self.versiones.select("profesional_sk", "especialidad"),
                "profesional_sk",
            )
            .collect()
        }
        self.assertEqual(detalle["c04"].profesional_sk, p2[0].profesional_sk)
        self.assertEqual(detalle["c04"].especialidad, "medicina-general")
        self.assertEqual(detalle["c05"].profesional_sk, p2[1].profesional_sk)
        self.assertEqual(detalle["c05"].especialidad, "cardiologia")

        publicados = self.hechos.filter(self.hechos.cita_id == "c01")
        nuevos = publicados.withColumn("mes", F.lit(11))
        afectadas = particiones.particiones_afectadas(nuevos, publicados)
        self.assertEqual(afectadas.columns, ["anio", "mes"])
        self.assertEqual(
            [tuple(f) for f in afectadas.orderBy("anio", "mes").collect()],
            [(2026, 10), (2026, 11)],
        )
        sin_publicados = particiones.particiones_afectadas(
            nuevos, publicados.limit(0)
        )
        self.assertEqual(sin_publicados.columns, ["anio", "mes"])
        self.assertEqual(
            [tuple(f) for f in sin_publicados.collect()], [(2026, 11)]
        )


@unittest.skipUnless(not _MOTIVO_SKIP, f"omitido: {', '.join(_MOTIVO_SKIP)}")
class Scd2Spark(unittest.TestCase):
    """Req: SCD2 — historia de especialidad y asociación por creación de cita."""

    @classmethod
    def setUpClass(cls):
        from jobs.transformacion import dedup, scd2
        from jobs.comun.spark import sesion_prueba

        cls.spark = sesion_prueba("medicitas-scd2")
        cls.snapshots = _dataFrame(cls.spark, "profesionales", _profesionales_snapshots())
        primero = dedup.deduplicar(_validar_lote(cls.spark, "citas_lote1.csv"))
        publicados = primero.vigentes.select(
            "clinica_id",
            "cita_id",
            primero.vigentes["version"].alias("version_aplicada"),
        )
        segundo = dedup.deduplicar(
            _validar_lote(cls.spark, "citas_lote2.csv"), publicados
        )
        cls.citas = dedup.deduplicar(
            primero.vigentes.unionByName(segundo.vigentes)
        ).vigentes
        cls.versiones = scd2.construir_versiones(cls.snapshots)
        cls.snapshots.cache()
        cls.citas.cache()
        cls.versiones.cache()
        cls.citas.count()
        cls.versiones.count()

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_SCD2_el_cambio_repetido_no_crea_otra_version(self):
        from pyspark.sql import functions as F

        from jobs.transformacion import scd2

        self.assertEqual(
            self.versiones.columns,
            [
                "profesional_sk",
                "profesional_id",
                "clinica_id",
                "especialidad",
                "vigente_desde",
                "vigente_hasta",
                "es_actual",
            ],
        )
        conteos = {
            f.profesional_id: f.total
            for f in self.versiones.groupBy("profesional_id").count().withColumnRenamed("count", "total").collect()
        }
        self.assertEqual(conteos, {"p1": 1, "p2": 2, "p3": 1, "p4": 1})

        repetidas = scd2.construir_versiones(
            self.snapshots.unionByName(self.snapshots)
        )
        orden = ["clinica_id", "profesional_id", "vigente_desde"]
        self.assertEqual(
            [f.asDict() for f in repetidas.orderBy(*orden).collect()],
            [f.asDict() for f in self.versiones.orderBy(*orden).collect()],
        )

        esperado = o.esperado()["scd2"]["p2"]
        filas = (
            self.versiones.filter(self.versiones.profesional_id == "p2")
            .orderBy("vigente_desde")
            .select(
                "profesional_sk",
                "especialidad",
                F.unix_micros("vigente_desde").alias("desde"),
                F.unix_micros("vigente_hasta").alias("hasta"),
                "es_actual",
            )
            .collect()
        )
        self.assertEqual(len(filas), len(esperado))
        for fila, version in zip(filas, esperado):
            self.assertEqual(fila.especialidad, version["especialidad"])
            self.assertEqual(fila.desde, _micros(version["desde"]))
            self.assertEqual(
                fila.hasta,
                None if version["hasta"] is None else _micros(version["hasta"]),
            )
            self.assertEqual(fila.es_actual, version["actual"])
            sk = hashlib.sha256(
                f"clinica-norte|p2|{_micros(version['desde'])}".encode()
            ).hexdigest()[:16]
            self.assertEqual(fila.profesional_sk, sk)

    def test_SCD2_vigencias_sin_solape_y_una_sola_actual(self):
        from pyspark.sql import functions as F

        filas = (
            self.versiones.orderBy("clinica_id", "profesional_id", "vigente_desde")
            .select(
                "clinica_id",
                "profesional_id",
                F.unix_micros("vigente_desde").alias("desde"),
                F.unix_micros("vigente_hasta").alias("hasta"),
                "es_actual",
            )
            .collect()
        )
        por_clave = {}
        for fila in filas:
            por_clave.setdefault((fila.clinica_id, fila.profesional_id), []).append(fila)

        self.assertEqual(len(por_clave), 4)
        for versiones in por_clave.values():
            self.assertEqual(sum(f.es_actual for f in versiones), 1)
            for anterior, siguiente in zip(versiones, versiones[1:]):
                self.assertIsNotNone(anterior.hasta)
                self.assertLess(anterior.desde, anterior.hasta)
                self.assertEqual(anterior.hasta, siguiente.desde)
                self.assertFalse(anterior.es_actual)
            self.assertIsNone(versiones[-1].hasta)
            self.assertTrue(versiones[-1].es_actual)

    def test_SCD2_cada_cita_conserva_la_especialidad_de_su_creacion(self):
        from jobs.transformacion import scd2

        asociadas = scd2.asociar_profesional(self.citas, self.versiones)
        esperado = o.esperado()
        self.assertEqual(asociadas.count(), esperado["lotes"]["hechos"])
        self.assertEqual(
            asociadas.columns,
            list(esquema.columnas_exigidas("citas")) + ["profesional_sk"],
        )
        self.assertEqual(
            asociadas.filter(asociadas.profesional_sk.isNotNull()).count(),
            esperado["lotes"]["hechos"],
        )

        detalle = asociadas.join(
            self.versiones.select("profesional_sk", "especialidad"),
            "profesional_sk",
            "left",
        )
        filas = {
            f.cita_id: f
            for f in detalle.filter(detalle.cita_id.isin("c03", "c04", "c05")).collect()
        }
        self.assertEqual(
            {cita_id: fila.especialidad for cita_id, fila in filas.items()},
            esperado["scd2"]["citas"],
        )
        self.assertEqual(filas["c03"].profesional_sk, filas["c04"].profesional_sk)
        self.assertNotEqual(filas["c04"].profesional_sk, filas["c05"].profesional_sk)

    def test_SCD2_rechaza_historia_invalida_y_asociaciones_ambiguas(self):
        from jobs.transformacion import scd2

        foto = _profesionales_control()[0]
        for columna in (
            "clinica_id",
            "profesional_id",
            "especialidad",
            "actualizado_en",
        ):
            with self.subTest(nulo=columna):
                snapshots = _dataFrame(
                    self.spark, "profesionales", [dict(foto, **{columna: None})]
                )
                with self.assertRaises(ValueError):
                    scd2.construir_versiones(snapshots)

        with self.subTest("especialidades contradictorias en el mismo instante"):
            snapshots = _dataFrame(
                self.spark,
                "profesionales",
                [foto, dict(foto, especialidad="cardiologia")],
            )
            with self.assertRaises(ValueError):
                scd2.construir_versiones(snapshots)

        from jobs.transformacion import particiones

        clinicas, servicios, versiones = _dimensiones_control(self.spark)
        base = _citas_lote("citas_lote1.csv")[0]
        with self.subTest("cita anterior a toda vigencia"):
            anterior = dict(
                base,
                cita_id="anterior_a_historia",
                creado_en="2026-08-01T08:00:00-06:00",
                inicio="2026-08-02T08:00:00-06:00",
                actualizado_en="2026-08-01T08:00:00-06:00",
            )
            with self.assertRaises(ValueError):
                particiones.construir_hechos(
                    _dataFrame(self.spark, "citas", [anterior]),
                    clinicas,
                    servicios,
                    versiones,
                )

        citas = _dataFrame(self.spark, "citas", [base])
        with self.subTest("clinica ausente"):
            with self.assertRaises(ValueError):
                particiones.construir_hechos(
                    citas, clinicas.limit(0), servicios, versiones
                )
        with self.subTest("servicio ausente"):
            with self.assertRaises(ValueError):
                particiones.construir_hechos(
                    citas, clinicas, servicios.limit(0), versiones
                )
        with self.subTest("asociacion duplicada"):
            with self.assertRaises(ValueError):
                particiones.construir_hechos(
                    citas, clinicas.unionByName(clinicas), servicios, versiones
                )

    def test_SCD2_cambiar_el_estado_no_mueve_la_cita_a_la_version_actual(self):
        from pyspark.sql import functions as F

        from jobs.transformacion import scd2

        crudas = [f for f in _citas_control() if f["cita_id"] == "c04"]
        self.assertEqual([f["estado"] for f in crudas], ["reservada", "reprogramada"])
        citas = _dataFrame(self.spark, "citas", crudas)
        creados = [f[0] for f in citas.select(F.unix_micros("creado_en")).distinct().collect()]
        self.assertEqual(creados, [_micros(crudas[0]["creado_en"])])
        cambio = o.esperado()["scd2"]["p2"][0]["hasta"]
        self.assertLess(creados[0], _micros(cambio))

        asociadas = scd2.asociar_profesional(citas, self.versiones)
        detalle = asociadas.join(
            self.versiones.select("profesional_sk", "especialidad", "es_actual"),
            "profesional_sk",
            "left",
        )
        filas = detalle.orderBy("version").collect()
        self.assertEqual(len(filas), 2)
        self.assertEqual([f.estado for f in filas], ["reservada", "reprogramada"])
        self.assertEqual(len({f.profesional_sk for f in filas}), 1)
        self.assertEqual([f.especialidad for f in filas], ["medicina-general"] * 2)
        self.assertEqual([f.es_actual for f in filas], [False, False])
        actual = self.versiones.filter(
            (self.versiones.profesional_id == "p2") & self.versiones.es_actual
        ).first()
        self.assertNotEqual(filas[0].profesional_sk, actual.profesional_sk)


if __name__ == "__main__":
    unittest.main()

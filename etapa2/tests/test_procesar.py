"""E2-4/E0-4: preparación histórica e incremental desde lotes reales."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ETAPA2 = TESTS.parent
if str(ETAPA2) not in sys.path:
    sys.path.insert(0, str(ETAPA2))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import oraculo as o
import test_transformacion as base

from jobs.comun import manifiesto
from jobs.comun.volumenes import Rutas
from jobs.extraccion import lote as lote_extractor
from jobs.extraccion.corte import Cursor

_OMITIR = base._MOTIVO_SKIP


def _profesionales(nombre: str) -> list[dict]:
    filas = o.leer(nombre)
    for fila in filas:
        fila["activo"] = True
    return filas


def _escribir_lote_real(
    spark,
    rutas: Rutas,
    nombre: str,
    citas: str,
    profesionales: str,
    desde: Cursor | None,
    hasta: Cursor,
) -> None:
    tablas = {
        "citas": base._dataFrame(spark, "citas", base._citas_lote(citas)),
        "profesionales": base._dataFrame(
            spark, "profesionales", _profesionales(profesionales)
        ),
        "clinicas": base._dataFrame(
            spark, "clinicas", base._clinicas_control()
        ),
        "servicios": base._dataFrame(
            spark, "servicios", base._servicios_control()
        ),
    }
    lote_extractor.escribir_lote(
        rutas, nombre, desde, hasta, tablas, reemplazar=True
    )


def _escribir_dos_lotes(spark, rutas: Rutas) -> tuple[str, str]:
    primero = Cursor(
        datetime(2026, 11, 5, 14, 0, tzinfo=timezone.utc), "c11"
    )
    ultimo = Cursor(
        datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc),
        "ffffffff-ffff-ffff-ffff-ffffffffffff",
    )
    _escribir_lote_real(
        spark,
        rutas,
        "historico",
        "citas_lote1.csv",
        "profesionales_lote1.csv",
        None,
        primero,
    )
    _escribir_lote_real(
        spark,
        rutas,
        "incremental",
        "citas_lote2.csv",
        "profesionales_lote2.csv",
        primero,
        ultimo,
    )
    return "historico", "incremental"


def _fixture_visible(spark, rutas: Rutas, nuevos) -> None:
    """Fija el estado visible para probar dedup; no ejercita publicación CR-7."""
    from pyspark.sql import Window
    from pyspark.sql import functions as F

    destino = rutas.warehouse / "hecho_cita"
    datos = nuevos
    if destino.exists():
        datos = spark.read.parquet(str(destino)).unionByName(nuevos)
    recientes = (
        datos.withColumn(
            "_prioridad",
            F.row_number().over(
                Window.partitionBy("clinica_id", "cita_id").orderBy(
                    F.col("version_aplicada").desc()
                )
            ),
        )
        .filter(F.col("_prioridad") == 1)
        .drop("_prioridad")
    )
    # Materializa antes de sobrescribir el mismo directorio leído por el fixture.
    estable = spark.createDataFrame(recientes.collect(), schema=nuevos.schema)
    estable.write.mode("overwrite").partitionBy("anio", "mes").parquet(str(destino))


def _preparado(rutas: Rutas, lote_id: str) -> Path:
    return rutas.estado / "preparados" / lote_id


def _contadores_preparados(rutas: Rutas, lote_id: str) -> dict:
    with (_preparado(rutas, lote_id) / "_PREPARADO.json").open(
        encoding="utf-8"
    ) as archivo:
        return json.load(archivo)


def _estado_visible(spark, rutas: Rutas) -> dict[str, dict]:
    filas = spark.read.parquet(str(rutas.warehouse / "hecho_cita")).collect()
    return {fila.cita_id: fila.asDict() for fila in filas}


def _historia_p2(spark, rutas: Rutas) -> list[dict]:
    historia = spark.read.parquet(str(rutas.estado / "historial_profesionales"))
    return [
        fila.asDict()
        for fila in historia.filter(historia.profesional_id == "p2")
        .orderBy("vigente_desde")
        .collect()
    ]


@unittest.skipUnless(not _OMITIR, f"omitido: {', '.join(_OMITIR)}")
class ProcesarLotesSpark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from jobs.comun.spark import sesion_prueba

        cls.spark = sesion_prueba("medicitas-procesar")

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory(dir=ETAPA2)
        self.addCleanup(self.temporal.cleanup)
        raiz = Path(self.temporal.name)
        self.rutas = Rutas(
            raw=raiz / "raw",
            warehouse=raiz / "warehouse",
            estado=raiz / "estado",
        )

    def test_E2_4_historica_mas_incremental_sin_huecos_ni_duplicados(self):
        from jobs.transformacion import procesar

        historico, incremental = _escribir_dos_lotes(self.spark, self.rutas)
        primero = procesar.procesar_lote(historico, self.rutas, self.spark)
        self.assertEqual(primero.unidad, "transformacion")
        self.assertEqual(primero.estado, "ok")
        self.assertEqual(
            (
                primero.leidas,
                primero.validas,
                primero.rechazadas,
                primero.aplicadas,
            ),
            (11, 11, 0, 11),
        )
        hechos_iniciales = self.spark.read.parquet(
            str(_preparado(self.rutas, historico) / "hechos")
        )
        self.assertEqual(hechos_iniciales.count(), 11)
        self.assertEqual(
            self.spark.read.parquet(
                str(self.rutas.estado / "cuarentena" / f"{historico}.parquet")
            ).count(),
            0,
        )
        for dimension, total in (
            ("dim_fecha", 1461),
            ("dim_clinica", 3),
            ("dim_servicio", 5),
            ("dim_profesional", 4),
        ):
            self.assertEqual(
                self.spark.read.parquet(
                    str(_preparado(self.rutas, historico) / dimension)
                ).count(),
                total,
            )

        # Solo un fixture fija lo visible; esta prueba no ejercita CR-7.
        _fixture_visible(self.spark, self.rutas, hechos_iniciales)
        segundo = procesar.procesar_lote(incremental, self.rutas, self.spark)
        self.assertEqual(
            (
                segundo.leidas,
                segundo.validas,
                segundo.rechazadas,
                segundo.aplicadas,
            ),
            (16, 12, 4, 10),
        )
        preparado2 = _preparado(self.rutas, incremental)
        nuevos = self.spark.read.parquet(str(preparado2 / "hechos"))
        self.assertEqual(nuevos.count(), 10)
        manifiesto2 = _contadores_preparados(self.rutas, incremental)
        self.assertEqual(
            manifiesto2,
            {
                "loteId": incremental,
                "leidas": 16,
                "validas": 12,
                "rechazadas": 4,
                "aplicadas": 10,
                "particiones": segundo.particiones,
            },
        )
        cuarentena = self.spark.read.parquet(
            str(self.rutas.estado / "cuarentena" / f"{incremental}.parquet")
        )
        self.assertEqual(cuarentena.count(), 4)
        self.assertEqual(
            {fila.cita_id: fila.motivo for fila in cuarentena.collect()},
            o.esperado()["rechazos"],
        )

        _fixture_visible(self.spark, self.rutas, nuevos)
        visible = _estado_visible(self.spark, self.rutas)
        esperado = o.esperado()["hechos"]
        self.assertEqual(len(visible), 13)
        self.assertEqual(set(visible), set(esperado))
        self.assertEqual(
            {
                cita_id: (
                    fila["clinica_id"],
                    fila["estado"],
                    fila["version_aplicada"],
                )
                for cita_id, fila in visible.items()
            },
            {
                cita_id: (
                    hecho["clinica"],
                    hecho["estado"],
                    hecho["version"],
                )
                for cita_id, hecho in esperado.items()
            },
        )
        self.assertEqual(visible["c07"]["version_aplicada"], 2)
        historia = _historia_p2(self.spark, self.rutas)
        self.assertEqual(len(historia), 2)
        self.assertEqual(
            [fila["especialidad"] for fila in historia],
            ["medicina-general", "cardiologia"],
        )

        repetido = procesar.procesar_lote(incremental, self.rutas, self.spark)
        self.assertEqual(repetido.estado, "ok")
        self.assertEqual(
            (
                repetido.leidas,
                repetido.validas,
                repetido.rechazadas,
                repetido.aplicadas,
                repetido.particiones,
            ),
            (16, 12, 4, 0, 0),
        )
        self.assertEqual(
            self.spark.read.parquet(str(preparado2 / "hechos")).count(), 0
        )
        self.assertEqual(_estado_visible(self.spark, self.rutas), visible)
        self.assertEqual(_historia_p2(self.spark, self.rutas), historia)
        self.assertEqual(_contadores_preparados(self.rutas, incremental)["aplicadas"], 0)

    def test_E2_4_recupera_respaldos_de_historia_y_preparado(self):
        from jobs.transformacion import procesar

        historico, incremental = _escribir_dos_lotes(self.spark, self.rutas)
        procesar.procesar_lote(historico, self.rutas, self.spark)
        historia = self.rutas.estado / "historial_profesionales"
        respaldo_historia = historia.with_name(
            ".historial_profesionales.anterior-interrumpido"
        )
        # Corte tras renombrar la historia completa y antes de publicar la nueva.
        os.replace(historia, respaldo_historia)

        procesar.procesar_lote(incremental, self.rutas, self.spark)
        self.assertFalse(respaldo_historia.exists())
        self.assertEqual(
            [fila["especialidad"] for fila in _historia_p2(self.spark, self.rutas)],
            ["medicina-general", "cardiologia"],
        )

        contadores = _contadores_preparados(self.rutas, incremental)
        preparado = _preparado(self.rutas, incremental)
        respaldo_preparado = preparado.with_name(
            f".{preparado.name}.anterior-interrumpido"
        )
        os.replace(preparado, respaldo_preparado)
        procesar.procesar_lote(incremental, self.rutas, self.spark)
        self.assertFalse(respaldo_preparado.exists())
        self.assertEqual(_contadores_preparados(self.rutas, incremental), contadores)

    def test_E2_4_count_del_manifiesto_incorrecto_no_deja_preparado(self):
        from jobs.transformacion import procesar

        corte = Cursor(
            datetime(2026, 12, 1, tzinfo=timezone.utc),
            "ffffffff-ffff-ffff-ffff-ffffffffffff",
        )
        _escribir_lote_real(
            self.spark,
            self.rutas,
            "roto",
            "citas_lote1.csv",
            "profesionales_lote1.csv",
            None,
            corte,
        )
        datos = manifiesto.leer(self.rutas.lote("roto"))
        datos["filas"]["citas"] += 1
        manifiesto.escribir(self.rutas.lote("roto"), datos)

        with self.assertRaises(ValueError):
            procesar.procesar_lote("roto", self.rutas, self.spark)
        self.assertFalse(_preparado(self.rutas, "roto").exists())

    def test_E0_4_cli_imprime_json_y_falla_sin_preparado_invalido(self):
        corte = Cursor(
            datetime(2026, 12, 1, tzinfo=timezone.utc),
            "ffffffff-ffff-ffff-ffff-ffffffffffff",
        )
        _escribir_lote_real(
            self.spark,
            self.rutas,
            "cli-valido",
            "citas_lote1.csv",
            "profesionales_lote1.csv",
            None,
            corte,
        )
        _escribir_lote_real(
            self.spark,
            self.rutas,
            "cli-roto",
            "citas_lote1.csv",
            "profesionales_lote1.csv",
            None,
            corte,
        )
        datos = manifiesto.leer(self.rutas.lote("cli-roto"))
        datos["filas"]["citas"] = 0
        manifiesto.escribir(self.rutas.lote("cli-roto"), datos)
        entorno = os.environ.copy()
        entorno.update(
            ETL_RAW_DIR=str(self.rutas.raw),
            ETL_WAREHOUSE_DIR=str(self.rutas.warehouse),
            ETL_ESTADO_DIR=str(self.rutas.estado),
        )

        def ejecutar(lote_id: str):
            return subprocess.run(
                [sys.executable, "-m", "jobs.transformacion.procesar", "--lote", lote_id],
                cwd=ETAPA2,
                env=entorno,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )

        valido = ejecutar("cli-valido")
        self.assertEqual(valido.returncode, 0, valido.stderr)
        self.assertEqual(len(valido.stdout.strip().splitlines()), 1, valido.stdout)
        salida_valida = json.loads(valido.stdout)
        self.assertEqual(salida_valida["unidad"], "transformacion")
        self.assertEqual(salida_valida["lote"], "cli-valido")
        self.assertEqual(salida_valida["estado"], "ok")
        self.assertEqual(salida_valida["aplicadas"], 11)
        self.assertTrue(
            (_preparado(self.rutas, "cli-valido") / "_PREPARADO.json").is_file()
        )

        invalido = ejecutar("cli-roto")
        self.assertEqual(invalido.returncode, 2, invalido.stderr)
        self.assertEqual(len(invalido.stdout.strip().splitlines()), 1, invalido.stdout)
        salida_invalida = json.loads(invalido.stdout)
        self.assertEqual(salida_invalida["unidad"], "transformacion")
        self.assertEqual(salida_invalida["estado"], "validacion")
        self.assertFalse(_preparado(self.rutas, "cli-roto").exists())


if __name__ == "__main__":
    unittest.main()

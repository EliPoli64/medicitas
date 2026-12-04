"""Materializa el fixture E0-3 en el Metastore (sustituto hasta el DAG real)."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import Row, SparkSession

from jobs.comun import salida
from jobs.comun.spark import sesion_desde_warehouse
from jobs.comun.volumenes import Rutas
from jobs.indicadores.fixture import (
    _esquema_dim_clinica,
    _esquema_dim_fecha,
    _esquema_dim_profesional,
    _esquema_dim_servicio,
    _esquema_hecho,
    _importar_oraculo,
    asegurar_oraculo_en_path,
    filas_dim_clinica,
    filas_dim_fecha,
    filas_dim_profesional,
    filas_dim_servicio,
    filas_hecho,
)

_LOTE = "fixture-control"
_BD = "analitica"


def _df(spark: SparkSession, filas: list[dict], esquema):
    if not filas:
        raise ValueError("fixture sin filas")
    return spark.createDataFrame([Row(**f) for f in filas], schema=esquema)


def _tabla_externa_simple(spark: SparkSession, nombre: str, ubicacion: Path, ddl: str) -> None:
    spark.sql(f"DROP TABLE IF EXISTS {_BD}.{nombre}")
    spark.sql(ddl.format(loc=str(ubicacion).replace("\\", "/")))


def publicar(spark: SparkSession, rutas: Rutas) -> salida.Resultado:
    """Req: E2-7 — Parquet en warehouse + catálogo Hive idempotente."""
    asegurar_oraculo_en_path()
    o = _importar_oraculo()
    esperado_lotes = o.esperado()["lotes"]
    crudos = list(o.procesar()["hechos"].values())
    hechos = filas_hecho(o)
    n_hechos = len(hechos)

    base = rutas.warehouse / _BD
    base.mkdir(parents=True, exist_ok=True)

    spark.sql(f"DROP DATABASE IF EXISTS {_BD} CASCADE")
    spark.sql(f"CREATE DATABASE {_BD} LOCATION '{base.as_posix()}'")
    spark.sql(f"USE {_BD}")

    dims = {
        "dim_fecha": (filas_dim_fecha(hechos), _esquema_dim_fecha(), base / "dim_fecha"),
        "dim_clinica": (filas_dim_clinica(crudos), _esquema_dim_clinica(), base / "dim_clinica"),
        "dim_servicio": (filas_dim_servicio(crudos), _esquema_dim_servicio(), base / "dim_servicio"),
        "dim_profesional": (filas_dim_profesional(o), _esquema_dim_profesional(), base / "dim_profesional"),
    }
    for nombre, (filas, esquema, path) in dims.items():
        path.mkdir(parents=True, exist_ok=True)
        _df(spark, filas, esquema).write.mode("overwrite").parquet(path.as_posix())

    hecho_path = base / "hecho_cita"
    _df(spark, hechos, _esquema_hecho()).write.mode("overwrite").partitionBy("anio", "mes").parquet(
        hecho_path.as_posix()
    )

    ultima = [
        {
            "lote_id": _LOTE,
            "completado_en": datetime.now(timezone.utc),
            "leidas": int(esperado_lotes["leidas"]),
            "validas": int(esperado_lotes["validas"]),
            "rechazadas": int(esperado_lotes["rechazadas"]),
            "aplicadas": int(esperado_lotes["hechos"]),
        }
    ]
    from pyspark.sql.types import IntegerType, StringType, StructField, StructType, TimestampType

    sch_ultima = StructType(
        [
            StructField("lote_id", StringType()),
            StructField("completado_en", TimestampType()),
            StructField("leidas", IntegerType()),
            StructField("validas", IntegerType()),
            StructField("rechazadas", IntegerType()),
            StructField("aplicadas", IntegerType()),
        ]
    )
    ultima_path = base / "ultima_carga"
    _df(spark, ultima, sch_ultima).write.mode("overwrite").parquet(ultima_path.as_posix())

    from pyspark.sql.types import LongType

    sch_estado = StructType(
        [
            StructField("estado", StringType()),
            StructField("publicacion_id", StringType()),
            StructField("generacion", LongType()),
            StructField("actualizado_en", TimestampType()),
        ]
    )
    estado_path = base / "estado_publicacion"
    _df(
        spark,
        [
            {
                "estado": "completo",
                "publicacion_id": _LOTE,
                "generacion": 1,
                "actualizado_en": datetime.now(timezone.utc),
            }
        ],
        sch_estado,
    ).write.mode("overwrite").parquet(estado_path.as_posix())

    # Metastore: Spark ya escribió; uid 1000 solo valida LOCATION existente.
    _tabla_externa_simple(
        spark,
        "dim_fecha",
        dims["dim_fecha"][2],
        """
        CREATE EXTERNAL TABLE analitica.dim_fecha (
          fecha_sk INT, fecha TIMESTAMP, anio INT, mes INT,
          trimestre INT, dia_semana INT, es_fin_semana BOOLEAN
        ) STORED AS PARQUET LOCATION '{loc}'
        """,
    )
    _tabla_externa_simple(
        spark,
        "dim_clinica",
        dims["dim_clinica"][2],
        """
        CREATE EXTERNAL TABLE analitica.dim_clinica (
          clinica_sk STRING, clinica_id STRING, identificador STRING, nombre STRING
        ) STORED AS PARQUET LOCATION '{loc}'
        """,
    )
    _tabla_externa_simple(
        spark,
        "dim_servicio",
        dims["dim_servicio"][2],
        """
        CREATE EXTERNAL TABLE analitica.dim_servicio (
          servicio_sk STRING, servicio_id STRING, clinica_id STRING,
          nombre STRING, duracion_minutos INT, especialidad STRING
        ) STORED AS PARQUET LOCATION '{loc}'
        """,
    )
    _tabla_externa_simple(
        spark,
        "dim_profesional",
        dims["dim_profesional"][2],
        """
        CREATE EXTERNAL TABLE analitica.dim_profesional (
          profesional_sk STRING, profesional_id STRING, clinica_id STRING, especialidad STRING,
          vigente_desde TIMESTAMP, vigente_hasta TIMESTAMP, es_actual BOOLEAN
        ) STORED AS PARQUET LOCATION '{loc}'
        """,
    )
    _tabla_externa_simple(
        spark,
        "ultima_carga",
        ultima_path,
        """
        CREATE EXTERNAL TABLE analitica.ultima_carga (
          lote_id STRING, completado_en TIMESTAMP, leidas INT, validas INT,
          rechazadas INT, aplicadas INT
        ) STORED AS PARQUET LOCATION '{loc}'
        """,
    )
    _tabla_externa_simple(
        spark,
        "estado_publicacion",
        estado_path,
        """
        CREATE EXTERNAL TABLE analitica.estado_publicacion (
          estado STRING, publicacion_id STRING, generacion BIGINT,
          actualizado_en TIMESTAMP
        ) STORED AS PARQUET LOCATION '{loc}'
        """,
    )
    spark.sql("DROP TABLE IF EXISTS analitica.hecho_cita")
    spark.sql(
        f"""
        CREATE EXTERNAL TABLE analitica.hecho_cita (
          cita_sk STRING, cita_id STRING, clinica_id STRING, clinica_sk STRING,
          profesional_sk STRING, servicio_sk STRING, fecha_creacion_sk INT, fecha_atencion_sk INT,
          cita_origen_id STRING, estado STRING, version_aplicada BIGINT,
          creado_en TIMESTAMP, inicio TIMESTAMP, fin TIMESTAMP,
          duracion_minutos INT, horas_anticipacion DOUBLE
        ) PARTITIONED BY (anio INT, mes INT)
        STORED AS PARQUET LOCATION '{hecho_path.as_posix()}'
        """
    )
    spark.sql("MSCK REPAIR TABLE analitica.hecho_cita")

    return salida.Resultado(
        unidad="publicacion_fixture",
        lote=_LOTE,
        leidas=int(esperado_lotes["leidas"]),
        validas=int(esperado_lotes["validas"]),
        rechazadas=int(esperado_lotes["rechazadas"]),
        aplicadas=n_hechos,
        particiones=spark.sql("SHOW PARTITIONS analitica.hecho_cita").count(),
        estado="ok",
        detalle=f"hecho_cita={n_hechos}",
    )


def main() -> None:
    if os.environ.get("E2_SOLO_PRUEBAS") != "1" and os.environ.get("E2_INFRA") != "1":
        print(
            "publicar_fixture: solo para pruebas; exporte E2_SOLO_PRUEBAS=1 "
            "(reemplaza analitica con el oráculo del control)",
            file=sys.stderr,
        )
        raise SystemExit(3)
    rutas = Rutas.desde_entorno()
    rutas.preparar()
    spark = sesion_desde_warehouse(rutas.warehouse, app="medicitas-publicar-fixture")
    try:
        resultado = publicar(spark, rutas)
        resultado.imprimir()
        raise SystemExit(resultado.codigo())
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
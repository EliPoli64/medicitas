"""Dimensiones conformadas y claves estables del warehouse (CR-3)."""
from __future__ import annotations

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

from jobs.comun import esquema


def clave_tenant(clinica_id: Column, entidad_id: Column) -> Column:
    """Req: E2-7 — clave tenant determinista de 16 hex, reutilizable por SCD2."""
    return F.substring(
        F.sha2(F.concat(clinica_id, F.lit("|"), entidad_id), 256), 1, 16
    )


def dim_clinica(snapshot: DataFrame) -> DataFrame:
    """Req: E2-7 — una clínica por clave de negocio desde su snapshot E0-1."""
    esquema.validar_columnas("clinicas", snapshot.columns)
    return snapshot.select(
        clave_tenant(F.col("clinica_id"), F.col("clinica_id")).alias("clinica_sk"),
        "clinica_id",
        "identificador",
        "nombre",
    ).dropDuplicates(["clinica_id"])


def dim_servicio(snapshot: DataFrame) -> DataFrame:
    """Req: E2-7 — un servicio por clínica/servicio desde su snapshot E0-1."""
    esquema.validar_columnas("servicios", snapshot.columns)
    return snapshot.select(
        clave_tenant(F.col("clinica_id"), F.col("servicio_id")).alias("servicio_sk"),
        "servicio_id",
        "clinica_id",
        "nombre",
        "duracion_minutos",
        "especialidad",
    ).dropDuplicates(["clinica_id", "servicio_id"])


def dim_fecha(spark: SparkSession) -> DataFrame:
    """Req: E2-7 — calendario completo 2024–2027, sin depender de los hechos."""
    dias = spark.range(0, 1461).select(
        F.date_add(F.lit("2024-01-01").cast("date"), F.col("id").cast("int")).alias("fecha")
    )
    dia_iso = F.when(F.dayofweek("fecha") == 1, 7).otherwise(F.dayofweek("fecha") - 1)
    return dias.select(
        F.date_format("fecha", "yyyyMMdd").cast("int").alias("fecha_sk"),
        "fecha",
        F.year("fecha").alias("anio"),
        F.month("fecha").alias("mes"),
        F.quarter("fecha").alias("trimestre"),
        dia_iso.alias("dia_semana"),
        (dia_iso >= 6).alias("es_fin_semana"),
    )

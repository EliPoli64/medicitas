"""Historia SCD2 de profesionales y asociación temporal de citas (CR-4)."""
from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from jobs.comun import esquema
from jobs.transformacion.dimensiones import clave_tenant

_CLAVE = ["clinica_id", "profesional_id"]


def construir_versiones(snapshots: DataFrame) -> DataFrame:
    """Req: SCD2 — una versión estable por cambio de especialidad y tenant."""
    esquema.validar_columnas("profesionales", snapshots.columns)
    fotos = snapshots.select(
        "clinica_id", "profesional_id", "especialidad", "actualizado_en"
    ).dropDuplicates()
    orden = Window.partitionBy(*_CLAVE).orderBy("actualizado_en", "especialidad")
    comparadas = fotos.withColumn(
        "_especialidad_anterior", F.lag("especialidad").over(orden)
    ).withColumn("_instante_anterior", F.lag("actualizado_en").over(orden))
    cambios = comparadas.filter(
        F.col("_instante_anterior").isNull()
        | ~F.col("especialidad").eqNullSafe(F.col("_especialidad_anterior"))
    ).select(
        "clinica_id",
        "profesional_id",
        "especialidad",
        F.col("actualizado_en").alias("vigente_desde"),
    )

    por_version = Window.partitionBy(*_CLAVE).orderBy("vigente_desde")
    historia = cambios.withColumn(
        "vigente_hasta", F.lead("vigente_desde").over(por_version)
    )
    return historia.select(
        clave_tenant(
            F.col("clinica_id"),
            F.concat(
                F.col("profesional_id"),
                F.lit("|"),
                F.unix_micros(F.col("vigente_desde")),
            ),
        ).alias("profesional_sk"),
        "profesional_id",
        "clinica_id",
        "especialidad",
        "vigente_desde",
        "vigente_hasta",
        F.col("vigente_hasta").isNull().alias("es_actual"),
    )


def asociar_profesional(citas: DataFrame, versiones: DataFrame) -> DataFrame:
    """Req: SCD2 — LEFT JOIN por tenant/profesional y vigencia de creado_en."""
    esquema.validar_columnas("citas", citas.columns)
    pertenece = (
        (citas["clinica_id"] == versiones["clinica_id"])
        & (citas["profesional_id"] == versiones["profesional_id"])
        & (citas["creado_en"] >= versiones["vigente_desde"])
        & (
            versiones["vigente_hasta"].isNull()
            | (citas["creado_en"] < versiones["vigente_hasta"])
        )
    )
    return citas.join(versiones, pertenece, "left").select(
        *[citas[nombre] for nombre in citas.columns],
        versiones["profesional_sk"],
    )

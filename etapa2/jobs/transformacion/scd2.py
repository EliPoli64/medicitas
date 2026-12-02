"""Historia SCD2 de profesionales y asociación temporal de citas (CR-4)."""
from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from jobs.transformacion.dimensiones import clave_tenant
from jobs.transformacion.validacion import validar_esquema

_CLAVE = ["clinica_id", "profesional_id"]


class HistoriaProfesionalInvalida(ValueError):
    """El snapshot no permite construir una historia SCD2 determinista."""


def construir_versiones(snapshots: DataFrame) -> DataFrame:
    """Req: SCD2 — una versión estable por cambio de especialidad y tenant."""
    validar_esquema("profesionales", snapshots)
    obligatorias = [*_CLAVE, "especialidad", "actualizado_en"]
    nulo = F.lit(False)
    for nombre in obligatorias:
        nulo = nulo | F.col(nombre).isNull()
    if snapshots.filter(nulo).limit(1).count():
        raise HistoriaProfesionalInvalida(
            "clinica_id, profesional_id, especialidad y actualizado_en son obligatorios"
        )

    fotos = snapshots.select(*obligatorias).dropDuplicates()
    por_instante = fotos.groupBy(*_CLAVE, "actualizado_en").count()
    if por_instante.filter(F.col("count") > 1).limit(1).count():
        raise HistoriaProfesionalInvalida(
            "dos especialidades para la misma clínica, profesional y actualizado_en"
        )

    orden = Window.partitionBy(*_CLAVE).orderBy("actualizado_en")
    comparadas = fotos.withColumn(
        "_foto", F.row_number().over(orden)
    ).withColumn("_especialidad_anterior", F.lag("especialidad").over(orden))
    cambios = comparadas.filter(
        (F.col("_foto") == 1)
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
    validar_esquema("citas", citas)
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

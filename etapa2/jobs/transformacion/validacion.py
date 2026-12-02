"""Validación de citas y conservación de rechazos (CR-1)."""
from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from jobs.comun import esquema
from jobs.comun.volumenes import Rutas

ESTADOS = ("reservada", "atendida", "ausente", "cancelada", "reprogramada")


def validar_citas(
    citas: DataFrame,
    profesionales: DataFrame,
    servicios: DataFrame | None = None,
) -> tuple[DataFrame, DataFrame]:
    """Req: E2-5 — separa citas válidas y rechazadas con el primer motivo."""
    esquema.validar_columnas("citas", citas.columns)
    esquema.validar_columnas("profesionales", profesionales.columns)
    if servicios is not None:
        esquema.validar_columnas("servicios", servicios.columns)

    refs_profesional = profesionales.select(
        F.col("clinica_id").alias("_clinica_profesional"),
        F.col("profesional_id").alias("_profesional_referencia"),
    ).distinct()
    datos = citas.join(
        refs_profesional,
        (citas["clinica_id"] == refs_profesional["_clinica_profesional"])
        & (citas["profesional_id"] == refs_profesional["_profesional_referencia"]),
        "left",
    )

    motivo = (
        F.when(F.col("clinica_id").isNull() | (F.col("clinica_id") == ""), "clinica_vacia")
        .when(~F.coalesce(F.col("estado").isin(*ESTADOS), F.lit(False)), "estado_invalido")
        .when(F.col("inicio").isNull(), "inicio_nulo")
        .when(
            F.col("creado_en").isNull() | (F.col("fin") < F.col("inicio")),
            "fecha_invalida",
        )
        .when(F.col("_profesional_referencia").isNull(), "profesional_inexistente")
    )
    if servicios is not None:
        refs_servicio = servicios.select(
            F.col("clinica_id").alias("_clinica_servicio"),
            F.col("servicio_id").alias("_servicio_referencia"),
        ).distinct()
        datos = datos.join(
            refs_servicio,
            (datos["clinica_id"] == refs_servicio["_clinica_servicio"])
            & (datos["servicio_id"] == refs_servicio["_servicio_referencia"]),
            "left",
        )
        motivo = motivo.when(F.col("_servicio_referencia").isNull(), "servicio_inexistente")

    clasificadas = datos.withColumn("motivo", motivo)
    validas = clasificadas.filter(F.col("motivo").isNull()).select(*citas.columns)
    rechazadas = clasificadas.filter(F.col("motivo").isNotNull()).select(*citas.columns, "motivo")
    return validas, rechazadas


def escribir_cuarentena(rechazadas: DataFrame, rutas: Rutas, lote_id: str) -> str:
    """Req: E2-5 — reescribe la cuarentena del lote y devuelve su ruta."""
    destino = rutas.estado / "cuarentena" / f"{lote_id}.parquet"
    rechazadas.write.mode("overwrite").parquet(str(destino))
    return str(destino)

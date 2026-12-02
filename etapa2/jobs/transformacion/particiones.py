"""Hechos conformados y particiones afectadas, sin persistencia (CR-5)."""
from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from jobs.transformacion import dedup, scd2
from jobs.transformacion.dimensiones import clave_tenant

_CLAVE = ["clinica_id", "cita_id"]


class SinVigenciaProfesional(ValueError):
    """No existe una versión SCD2 que cubra el instante de creación."""


def _exigir(datos: DataFrame, columnas: set[str], nombre: str) -> None:
    if faltan := columnas - set(datos.columns):
        raise ValueError(f"{nombre}: faltan columnas {sorted(faltan)}")


def construir_hechos(
    citas: DataFrame,
    clinicas: DataFrame,
    servicios: DataFrame,
    profesionales: DataFrame,
) -> DataFrame:
    """Req: E2-7/E2-8 — integra dimensiones y devuelve una fila por cita."""
    _exigir(clinicas, {"clinica_id", "clinica_sk"}, "clinicas")
    _exigir(
        servicios,
        {"clinica_id", "servicio_id", "servicio_sk", "duracion_minutos"},
        "servicios",
    )
    _exigir(
        profesionales,
        {
            "clinica_id",
            "profesional_id",
            "profesional_sk",
            "vigente_desde",
            "vigente_hasta",
        },
        "profesionales",
    )
    vigentes = dedup.deduplicar(citas).vigentes
    total = vigentes.count()
    asociadas = scd2.asociar_profesional(vigentes, profesionales)
    if asociadas.filter(F.col("profesional_sk").isNull()).limit(1).count():
        raise SinVigenciaProfesional("cita sin vigencia profesional para creado_en")
    if asociadas.count() != total:
        raise ValueError("la asociación profesional multiplica citas")

    dim_clinicas = clinicas.select(
        F.col("clinica_id").alias("_clinica_dimension"),
        F.col("clinica_sk").alias("_clinica_sk"),
    )
    datos = asociadas.join(
        dim_clinicas,
        asociadas["clinica_id"] == dim_clinicas["_clinica_dimension"],
        "left",
    )
    if datos.filter(F.col("_clinica_sk").isNull()).limit(1).count():
        raise ValueError("cita sin clínica dimensional")

    dim_servicios = servicios.select(
        F.col("clinica_id").alias("_clinica_servicio"),
        F.col("servicio_id").alias("_servicio_dimension"),
        F.col("servicio_sk").alias("_servicio_sk"),
        F.col("duracion_minutos").alias("_duracion_minutos"),
    )
    datos = datos.join(
        dim_servicios,
        (datos["clinica_id"] == dim_servicios["_clinica_servicio"])
        & (datos["servicio_id"] == dim_servicios["_servicio_dimension"]),
        "left",
    )
    if datos.filter(F.col("_servicio_sk").isNull()).limit(1).count():
        raise ValueError("cita sin servicio dimensional")
    if datos.count() != total:
        raise ValueError("una asociación dimensional multiplica citas")

    # Las fechas de negocio usan la zona de sesión: America/Costa_Rica.
    return datos.select(
        clave_tenant(F.col("clinica_id"), F.col("cita_id")).alias("cita_sk"),
        "cita_id",
        "clinica_id",
        F.col("_clinica_sk").alias("clinica_sk"),
        "profesional_sk",
        F.col("_servicio_sk").alias("servicio_sk"),
        F.date_format("creado_en", "yyyyMMdd").cast("int").alias("fecha_creacion_sk"),
        F.date_format("inicio", "yyyyMMdd").cast("int").alias("fecha_atencion_sk"),
        "cita_origen_id",
        "estado",
        F.col("version").cast("bigint").alias("version_aplicada"),
        "creado_en",
        "inicio",
        "fin",
        F.col("_duracion_minutos").alias("duracion_minutos"),
        (
            (F.unix_micros("inicio") - F.unix_micros("creado_en"))
            / F.lit(3_600_000_000.0)
        ).alias("horas_anticipacion"),
        F.year("inicio").alias("anio"),
        F.month("inicio").alias("mes"),
    )


def particiones_afectadas(nuevos: DataFrame, publicados: DataFrame) -> DataFrame:
    """Req: E2-8 — incluye destino nuevo y origen publicado de las claves."""
    claves = nuevos.select(*_CLAVE).distinct()
    anteriores = publicados.join(claves, _CLAVE, "inner").select("anio", "mes")
    return nuevos.select("anio", "mes").unionByName(anteriores).distinct()

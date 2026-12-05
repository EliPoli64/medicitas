"""Deduplicación y control de versiones de citas (CR-2)."""
from __future__ import annotations

from typing import NamedTuple

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from jobs.comun import esquema
from jobs.transformacion.validacion import validar_esquema

_CLAVE = ["clinica_id", "cita_id"]
_COMPARABLES = (
    "estado",
    "cita_origen_id",
    "creado_en",
    "inicio",
    "fin",
    "profesional_id",
    "servicio_id",
    "actualizado_en",
)


class ConflictoVersion(ValueError):
    """La misma versión de una cita tiene dos contenidos incompatibles."""


class ResultadoDedup(NamedTuple):
    vigentes: DataFrame
    duplicados: DataFrame
    obsoletas: DataFrame


def deduplicar(citas: DataFrame, publicados: DataFrame | None = None) -> ResultadoDedup:
    """Req: E2-5/E2-3 — conserva una fila y la última versión por clínica/cita."""
    validar_esquema("citas", citas)
    columnas = list(citas.columns)

    por_registro = Window.partitionBy(*columnas).orderBy(*_CLAVE, "version")
    numeradas = citas.withColumn("_copia", F.row_number().over(por_registro))
    duplicados = numeradas.filter(F.col("_copia") > 1).select(*columnas)
    unicas = numeradas.filter(F.col("_copia") == 1).select(*columnas)

    por_version = unicas.groupBy(*_CLAVE, "version").count()
    if por_version.filter(F.col("count") > 1).limit(1).count():
        raise ConflictoVersion("misma clínica, cita y versión con contenidos distintos")

    comparadas = unicas
    if publicados is not None:
        requeridas = {*_CLAVE, "version_aplicada"}
        if faltan := requeridas - set(publicados.columns):
            raise esquema.EsquemaInvalido(f"publicados: faltan columnas {sorted(faltan)}")
        comparables = [nombre for nombre in _COMPARABLES if nombre in publicados.columns]
        aplicadas = publicados.select(
            *_CLAVE,
            "version_aplicada",
            *[
                F.col(nombre).alias(f"_publicado_{nombre}")
                for nombre in comparables
            ],
        )
        comparadas = unicas.join(aplicadas, _CLAVE, "left")
        if comparables:
            diferente = F.lit(False)
            for nombre in comparables:
                diferente = diferente | ~F.col(nombre).eqNullSafe(
                    F.col(f"_publicado_{nombre}")
                )
            misma_version = F.col("version_aplicada").isNotNull() & (
                F.col("version") == F.col("version_aplicada")
            )
            if comparadas.filter(misma_version & diferente).limit(1).count():
                raise ConflictoVersion(
                    "la versión ya publicada tiene otro contenido"
                )

    priorizadas = comparadas.withColumn(
        "_prioridad",
        F.row_number().over(
            Window.partitionBy(*_CLAVE).orderBy(F.col("version").desc())
        ),
    )
    elegidas = priorizadas.filter(F.col("_prioridad") == 1)
    obsoletas = priorizadas.filter(F.col("_prioridad") > 1).select(*columnas)
    if publicados is None:
        return ResultadoDedup(elegidas.select(*columnas), duplicados, obsoletas)

    es_obsoleta = F.col("version_aplicada").isNotNull() & (
        F.col("version") <= F.col("version_aplicada")
    )
    vigentes = elegidas.filter(~es_obsoleta).select(*columnas)
    obsoletas = obsoletas.unionByName(
        elegidas.filter(es_obsoleta).select(*columnas)
    )
    return ResultadoDedup(vigentes, duplicados, obsoletas)

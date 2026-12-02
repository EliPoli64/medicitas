"""Deduplicación y control de versiones de citas (CR-2)."""
from __future__ import annotations

from typing import NamedTuple

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from jobs.comun import esquema


class ResultadoDedup(NamedTuple):
    vigentes: DataFrame
    duplicados: DataFrame
    obsoletas: DataFrame


def deduplicar(citas: DataFrame, publicados: DataFrame | None = None) -> ResultadoDedup:
    """Req: E2-5/E2-3 — conserva una fila y la última versión por clínica/cita."""
    esquema.validar_columnas("citas", citas.columns)
    columnas = list(citas.columns)
    clave = ["clinica_id", "cita_id"]

    por_registro = Window.partitionBy(*columnas).orderBy(*clave, "version")
    numeradas = citas.withColumn("_copia", F.row_number().over(por_registro))
    duplicados = numeradas.filter(F.col("_copia") > 1).select(*columnas)
    unicas = numeradas.filter(F.col("_copia") == 1).select(*columnas)

    desempate = [
        F.col(nombre).asc_nulls_last()
        for nombre in columnas
        if nombre not in {*clave, "version", "actualizado_en"}
    ]
    por_clave = Window.partitionBy(*clave).orderBy(
        F.col("version").desc(),
        F.col("actualizado_en").desc_nulls_last(),
        *desempate,
    )
    priorizadas = unicas.withColumn("_prioridad", F.row_number().over(por_clave))
    elegidas = priorizadas.filter(F.col("_prioridad") == 1).select(*columnas)
    obsoletas = priorizadas.filter(F.col("_prioridad") > 1).select(*columnas)

    if publicados is None:
        return ResultadoDedup(elegidas, duplicados, obsoletas)

    requeridas = {*clave, "version_aplicada"}
    if faltan := requeridas - set(publicados.columns):
        raise esquema.EsquemaInvalido(f"publicados: faltan columnas {sorted(faltan)}")
    aplicadas = publicados.select(*requeridas)
    comparadas = elegidas.join(aplicadas, clave, "left")
    es_obsoleta = F.col("version_aplicada").isNotNull() & (
        F.col("version") <= F.col("version_aplicada")
    )
    vigentes = comparadas.filter(~es_obsoleta).select(*columnas)
    obsoletas = obsoletas.unionByName(
        comparadas.filter(es_obsoleta).select(*columnas)
    )
    return ResultadoDedup(vigentes, duplicados, obsoletas)

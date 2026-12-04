"""Escritura del lote crudo (E0-2, E2-3).

Orden obligatorio, y es lo que hace recuperable una extracción interrumpida:

    1. borrar el lote si ya existía con el mismo id (relectura idempotente)
    2. escribir los Parquet
    3. calcular sha256 de cada archivo y contar filas
    4. escribir ``_MANIFEST.json`` (último, atómico)

Si el proceso muere en 2 o 3 queda un directorio sin manifiesto: el resto del
pipeline no lo ve y la siguiente ejecución lo reescribe con el mismo id.
"""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

from ..comun import esquema, manifiesto
from ..comun.volumenes import Rutas
from .corte import Cursor


def _con_esquema(nombre: str, df):
    """Ajusta el DataFrame al esquema E0-1 antes de escribir el Parquet.

    JDBC devuelve `int` para un `integer` de Postgres, pero el contrato del
    lote declara `bigint`: sin este ajuste, el Parquet nace fuera de contrato
    y la transformación lo rechaza (pasó con `duracion_minutos`).
    """
    if nombre not in esquema.POR_NOMBRE:
        return df
    from pyspark.sql import functions as F  # noqa: PLC0415 - requiere Spark

    return df.select(
        [
            F.col(campo.name).cast(campo.dataType).alias(campo.name)
            for campo in esquema.schema_spark(nombre)
        ]
    )


def id_lote(hasta: Cursor) -> str:
    """Identificador determinista del corte: reintentar no crea dos lotes."""
    return hasta.actualizado_en.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def construir_manifiesto(
    lote_id: str,
    desde: Cursor | None,
    hasta: Cursor,
    filas: dict[str, int],
    sha256: dict[str, str],
    creado_en: datetime | None = None,
) -> dict:
    return {
        "loteId": lote_id,
        "esquema": manifiesto.ESQUEMA_VERSION,
        "corteDesde": desde.a_json() if desde is not None else None,
        "corteHasta": hasta.a_json(),
        "filas": dict(filas),
        "sha256": dict(sha256),
        "estado": "completo",
        "creadoEn": (creado_en or datetime.now(timezone.utc)).isoformat(),
    }


def escribir_lote(
    rutas: Rutas,
    lote_id: str,
    desde: Cursor | None,
    hasta: Cursor,
    tablas: dict,
    reemplazar: bool = False,
) -> dict:
    """Escribe los Parquet del lote y su manifiesto. Requiere Spark.

    Un lote completo no se pisa salvo con ``reemplazar=True``: los lotes
    completos se conservan para auditoría y el reproceso los reutiliza.
    """
    destino = rutas.lote(lote_id)
    if destino.exists():
        if manifiesto.lote_listo(destino) and not reemplazar:
            raise manifiesto.LoteIncompleto(
                f"{destino}: lote completo; use --rehacer para reescribirlo"
            )
        shutil.rmtree(destino)
    destino.mkdir(parents=True)

    filas: dict[str, int] = {}
    for nombre, df in tablas.items():
        df = _con_esquema(nombre, df)
        # Un archivo por fuente: el lote es pequeño y así el hash es del todo.
        df.coalesce(1).write.mode("overwrite").parquet(str(destino / nombre))
        filas[nombre] = int(df.count())

    sha256 = {
        str(archivo.relative_to(destino)): manifiesto.sha256_archivo(archivo)
        for archivo in sorted(destino.rglob("*.parquet"))
    }
    datos = construir_manifiesto(lote_id, desde, hasta, filas, sha256)
    manifiesto.escribir(destino, datos)
    return datos

"""Prepara un lote verificado para publicación, sin tocar la capa visible (CR-6).

Uso desde ``etapa2/`` o con ``PYTHONPATH=etapa2``::

    python -m jobs.transformacion.procesar --lote <id>

El directorio ``<Rutas.estado>/preparados/<loteId>`` aparece completo mediante
rename. La historia privada de profesionales se conserva entre ejecuciones,
incluso antes de que CR-7 publique las dimensiones.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Callable

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from jobs.comun import esquema, manifiesto, salida
from jobs.comun import spark as spark_comun
from jobs.comun.volumenes import Rutas
from jobs.transformacion import dedup, dimensiones, particiones, scd2, validacion

UNIDAD = "transformacion"
FUENTES = tuple(fuente.nombre for fuente in esquema.FUENTES)


class LoteInvalido(ValueError):
    """El manifiesto no corresponde al lote o no describe sus Parquet reales."""


def _leer_fuentes(lote_id: str, rutas: Rutas, spark: SparkSession) -> dict[str, DataFrame]:
    """Req: E2-4 — verifica identidad, cuatro fuentes, conteos y esquema E0-1."""
    carpeta = rutas.lote(lote_id)
    datos = manifiesto.verificar(carpeta)
    if datos["loteId"] != lote_id:
        raise LoteInvalido(
            f"manifiesto loteId={datos['loteId']!r}, esperado {lote_id!r}"
        )
    filas = datos["filas"]
    if not isinstance(filas, dict) or set(filas) != set(FUENTES):
        raise LoteInvalido(f"el manifiesto debe contar exactamente {list(FUENTES)}")
    if not carpeta.is_dir():
        raise LoteInvalido(f"{carpeta}: no es un directorio")

    leidas: dict[str, DataFrame] = {}
    for nombre in FUENTES:
        origen = carpeta / nombre
        if not origen.is_dir():
            raise LoteInvalido(f"{carpeta}: falta el directorio {nombre}/")
        tabla = spark.read.parquet(str(origen))
        validacion.validar_esquema(nombre, tabla)
        esperado = filas[nombre]
        if isinstance(esperado, bool) or not isinstance(esperado, int):
            raise LoteInvalido(f"filas[{nombre!r}] no es un entero")
        obtenido = int(tabla.count())
        if obtenido != esperado:
            raise LoteInvalido(
                f"filas[{nombre!r}]={esperado}, Parquet tiene {obtenido}"
            )
        leidas[nombre] = tabla
    return leidas


def _fotos_anteriores(spark: SparkSession, rutas: Rutas) -> DataFrame | None:
    privada = rutas.estado / "historial_profesionales"
    _recuperar_directorio(privada)
    publicada = rutas.warehouse / "dim_profesional"
    origen = privada if privada.exists() else publicada if publicada.exists() else None
    if origen is None:
        return None
    return spark.read.parquet(str(origen)).select(
        "profesional_id",
        "clinica_id",
        "especialidad",
        F.lit(True).alias("activo"),
        F.col("vigente_desde").alias("actualizado_en"),
    )


def _sustituir_directorio(temporal: Path, destino: Path) -> None:
    if not destino.exists():
        os.replace(temporal, destino)
        return
    respaldo = destino.with_name(f".{destino.name}.anterior-{uuid.uuid4().hex}")
    os.replace(destino, respaldo)
    try:
        os.replace(temporal, destino)
    except Exception:
        os.replace(respaldo, destino)
        raise
    shutil.rmtree(respaldo)


def _recuperar_directorio(destino: Path) -> None:
    """Restaura el último directorio completo si el corte dejó solo el respaldo."""
    respaldos = sorted(destino.parent.glob(f".{destino.name}.anterior-*"))
    if not respaldos:
        return
    if destino.exists():
        for respaldo in respaldos:
            shutil.rmtree(respaldo)
        return
    os.replace(respaldos[0], destino)
    for respaldo in respaldos[1:]:
        shutil.rmtree(respaldo)


def _escribir_atomico(destino: Path, escribir: Callable[[Path], None]) -> None:
    """Completa un hermano temporal y solo entonces sustituye el directorio final."""
    _recuperar_directorio(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = Path(tempfile.mkdtemp(prefix=".tmp-", dir=destino.parent))
    try:
        escribir(temporal)
        _sustituir_directorio(temporal, destino)
    finally:
        if temporal.exists():
            shutil.rmtree(temporal, ignore_errors=True)


def _guardar_historia(historia: DataFrame, rutas: Rutas) -> None:
    _escribir_atomico(
        rutas.estado / "historial_profesionales",
        lambda temporal: historia.write.mode("overwrite").parquet(str(temporal)),
    )


def _guardar_preparado(
    lote_id: str,
    rutas: Rutas,
    hechos: DataFrame,
    dims: dict[str, DataFrame],
    resultado: salida.Resultado,
) -> None:
    destino = rutas.estado / "preparados" / lote_id

    def escribir(temporal: Path) -> None:
        hechos.write.mode("overwrite").parquet(str(temporal / "hechos"))
        for nombre, datos in dims.items():
            datos.write.mode("overwrite").parquet(str(temporal / nombre))
        contadores = {
            "loteId": lote_id,
            "leidas": resultado.leidas,
            "validas": resultado.validas,
            "rechazadas": resultado.rechazadas,
            "aplicadas": resultado.aplicadas,
            "particiones": resultado.particiones,
        }
        with (temporal / "_PREPARADO.json").open(
            "w", encoding="utf-8", newline="\n"
        ) as archivo:
            json.dump(contadores, archivo, ensure_ascii=False, indent=2)
            archivo.write("\n")
            archivo.flush()
            os.fsync(archivo.fileno())

    _escribir_atomico(destino, escribir)


def procesar_lote(lote_id: str, rutas: Rutas, spark: SparkSession) -> salida.Resultado:
    """Req: E2-4/E2-5/E2-8 — prepara un lote validado, deduplicado y con dimensiones.

    No lee un warehouse con publicación pendiente: dos CLI en paralelo no deben
    preparar contra una capa a medio publicar (m-05).
    """
    if spark_comun.publicacion_pendiente(rutas.warehouse):
        raise RuntimeError(
            "warehouse bloqueado: hay una publicación pendiente; reintente publicar"
        )
    """Req: E2-4 — aplica el mismo camino a carga histórica e incremental."""
    tablas = _leer_fuentes(lote_id, rutas, spark)
    citas = tablas["citas"]
    validas, rechazadas = validacion.validar_citas(
        citas, tablas["profesionales"], tablas["servicios"]
    )
    leidas = int(citas.count())
    total_rechazadas = int(rechazadas.count())
    validacion.escribir_cuarentena(rechazadas, rutas, lote_id)

    visibles = rutas.warehouse / "hecho_cita"
    publicados = spark.read.parquet(str(visibles)) if visibles.exists() else None
    pendientes = dedup.deduplicar(validas, publicados).vigentes

    anteriores = _fotos_anteriores(spark, rutas)
    snapshots = tablas["profesionales"]
    if anteriores is not None:
        snapshots = anteriores.unionByName(snapshots)
    profesionales = scd2.construir_versiones(snapshots)
    dims = {
        "dim_fecha": dimensiones.dim_fecha(spark),
        "dim_clinica": dimensiones.dim_clinica(tablas["clinicas"]),
        "dim_servicio": dimensiones.dim_servicio(tablas["servicios"]),
        "dim_profesional": profesionales,
    }
    hechos = particiones.construir_hechos(
        pendientes,
        dims["dim_clinica"],
        dims["dim_servicio"],
        profesionales,
    )
    referencia_particiones = publicados if publicados is not None else hechos.limit(0)
    total_particiones = int(
        particiones.particiones_afectadas(hechos, referencia_particiones).count()
    )
    resultado = salida.Resultado(
        unidad=UNIDAD,
        lote=lote_id,
        leidas=leidas,
        validas=leidas - total_rechazadas,
        rechazadas=total_rechazadas,
        aplicadas=int(hechos.count()),
        particiones=total_particiones,
    )

    # Materializa todo lo que lee la historia anterior antes de reemplazarla.
    _guardar_preparado(lote_id, rutas, hechos, dims, resultado)
    _guardar_historia(profesionales, rutas)
    return resultado


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobs.transformacion.procesar", description=__doc__)
    parser.add_argument("--lote", required=True, help="identificador del lote crudo verificado")
    args = parser.parse_args(argv)
    rutas = Rutas.desde_entorno()
    spark = None
    try:
        rutas.preparar()
        spark = spark_comun.sesion_prueba("medicitas-transformacion")
        resultado = procesar_lote(args.lote, rutas, spark)
    except (manifiesto.LoteIncompleto, esquema.EsquemaInvalido, ValueError) as exc:
        print(f"{UNIDAD}: {type(exc).__name__}: {exc}", file=sys.stderr)
        resultado = salida.error(
            UNIDAD,
            f"{type(exc).__name__}: {exc}",
            lote=args.lote,
            estado="validacion",
        )
    except Exception as exc:  # noqa: BLE001 - E0-4 exige distinguir infraestructura
        print(f"{UNIDAD}: {type(exc).__name__}: {exc}", file=sys.stderr)
        resultado = salida.error(
            UNIDAD, f"{type(exc).__name__}: {exc}", lote=args.lote
        )
    finally:
        if spark is not None:
            spark.stop()
    resultado.imprimir()
    return resultado.codigo()


if __name__ == "__main__":
    raise SystemExit(main())

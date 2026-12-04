"""Publicación recuperable del warehouse (CR-7)."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from jobs.comun import salida
from jobs.comun import spark as spark_comun
from jobs.comun.volumenes import Rutas
from jobs.publicacion import registro, staging

UNIDAD = "publicacion"


def _leer_publicados(spark: SparkSession, rutas: Rutas) -> DataFrame | None:
    ruta = rutas.warehouse / "hecho_cita"
    if not ruta.is_dir():
        return None
    return spark.read.parquet(str(ruta))


def _validar_retroceso(hechos: DataFrame, publicados: DataFrame | None) -> None:
    if publicados is None:
        return
    anteriores = publicados.select(
        "clinica_id",
        "cita_id",
        F.col("version_aplicada").alias("_publicada"),
    )
    cruce = hechos.select("clinica_id", "cita_id", "version_aplicada").join(
        anteriores, ["clinica_id", "cita_id"], "inner"
    )
    if cruce.filter(F.col("_publicada") > F.col("version_aplicada")).limit(1).count():
        raise staging.PreparadoInvalido(
            "hechos: una versión publicada es mayor que la del preparado"
        )


def _datos_pendiente(
    publicacion_id: str,
    lote_id: str,
    rutas: Rutas,
    meta: dict,
    particiones: list[tuple[int, int]],
    creado_en: str,
) -> dict:
    return {
        "publicacion_id": publicacion_id,
        "lote": lote_id,
        "estado": "pendiente",
        "creado_en": creado_en,
        "actualizado_en": registro.ahora(),
        "particiones": [f"{anio:04d}-{mes:02d}" for anio, mes in particiones],
        "hechos": meta["aplicadas"],
        "staging": str(rutas.warehouse / "_publicacion" / publicacion_id),
    }


def _publicar(
    lote_id: str, rutas: Rutas, spark: SparkSession, dry_run: bool
) -> salida.Resultado:
    spark.conf.set("spark.sql.session.timeZone", "America/Costa_Rica")
    meta, tablas = staging.leer_preparado(lote_id, rutas, spark)
    hechos = tablas["hechos"]
    dims = {nombre: tablas[nombre] for nombre in staging.DIMS}
    staging.validar_hechos(hechos)
    staging.validar_dimensiones(dims)
    staging.validar_referencias(hechos, dims)

    publicados = _leer_publicados(spark, rutas)
    if publicados is not None:
        staging.validar_referencias(publicados, dims)
        _validar_retroceso(hechos, publicados)
    particiones = staging.particiones_afectadas(hechos, publicados)

    if dry_run:
        if registro.leer_pendiente(rutas) is not None:
            raise registro.PublicacionEnCurso(
                "hay una publicación pendiente; reintente sin --dry-run"
            )
        return salida.Resultado(
            unidad=UNIDAD,
            lote=lote_id,
            leidas=meta["leidas"],
            validas=meta["validas"],
            rechazadas=meta["rechazadas"],
            aplicadas=0,
            particiones=len(particiones),
            detalle="dry-run: preparado válido",
        )

    pendiente = registro.leer_pendiente(rutas)
    if pendiente is not None and pendiente.get("lote") != lote_id:
        raise registro.PublicacionEnCurso(
            f"publicación pendiente del lote {pendiente.get('lote')!r}"
        )
    if pendiente is None and lote_id in registro.lotes_aplicados(rutas):
        return salida.Resultado(
            unidad=UNIDAD,
            lote=lote_id,
            leidas=meta["leidas"],
            validas=meta["validas"],
            rechazadas=meta["rechazadas"],
            aplicadas=meta["aplicadas"],
            particiones=meta["particiones"],
            detalle="lote ya publicado; sin cambios",
        )

    if staging.recuperar_respaldos(rutas.warehouse):
        # El primer cálculo pudo leer un warehouse sin la partición respaldada.
        publicados = _leer_publicados(spark, rutas)
        if publicados is not None:
            staging.validar_referencias(publicados, dims)
            _validar_retroceso(hechos, publicados)
        particiones = staging.particiones_afectadas(hechos, publicados)
    publicacion_id = (
        pendiente.get("publicacion_id") if pendiente is not None else f"pub-{lote_id}"
    )
    raiz_staging = staging.construir_staging(
        spark, rutas, publicacion_id, hechos, dims, particiones
    )
    creado_en = (
        pendiente.get("creado_en") if pendiente is not None else registro.ahora()
    )
    datos = _datos_pendiente(
        publicacion_id, lote_id, rutas, meta, particiones, creado_en
    )
    if pendiente is None:
        if not registro.crear_pendiente(rutas, datos):
            raise registro.PublicacionEnCurso("aviso de publicación ya existente")
    else:
        registro.actualizar_pendiente(rutas, datos)
    registro.anotar(
        rutas,
        {
            "evento": "pendiente",
            "publicacion_id": publicacion_id,
            "lote": lote_id,
            "hechos": meta["aplicadas"],
            "particiones": datos["particiones"],
        },
    )

    staging.aplicar_estado_publicacion(rutas, spark, "pendiente", publicacion_id, 0)
    staging.aplicar_dimensiones(rutas, dims)
    staging.aplicar_particiones(
        raiz_staging,
        rutas.warehouse,
        particiones,
        al_completar=lambda anio, mes: registro.anotar(
            rutas,
            {
                "evento": "completa",
                "publicacion_id": publicacion_id,
                "lote": lote_id,
                "particion": f"{anio:04d}-{mes:02d}",
            },
        ),
    )

    completado_en = datetime.now(timezone.utc)
    staging.aplicar_ultima_carga(
        rutas,
        spark,
        (
            lote_id,
            completado_en,
            meta["leidas"],
            meta["validas"],
            meta["rechazadas"],
            meta["aplicadas"],
        ),
    )
    generacion = registro.leer_generacion(rutas)
    numero = int(generacion.get("generacion", 0))
    if generacion.get("publicacion_id") != publicacion_id:
        numero += 1
    registro.escribir_generacion(
        rutas,
        {
            "generacion": numero,
            "publicacion_id": publicacion_id,
            "lote": lote_id,
            "publicado_en": completado_en.isoformat(),
            "particiones": datos["particiones"],
            "aplicadas": meta["aplicadas"],
        },
    )
    registro.registrar_lote(
        rutas,
        {
            "lote_id": lote_id,
            "publicacion_id": publicacion_id,
            "completado_en": completado_en.isoformat(),
            "aplicadas": meta["aplicadas"],
            "particiones": datos["particiones"],
        },
    )
    registro.anotar(
        rutas,
        {
            "evento": "finalizada",
            "publicacion_id": publicacion_id,
            "lote": lote_id,
            "generacion": numero,
        },
    )
    staging.aplicar_estado_publicacion(rutas, spark, "completo", publicacion_id, numero)
    registro.borrar_pendiente(rutas)
    staging.limpiar_staging(raiz_staging)
    return salida.Resultado(
        unidad=UNIDAD,
        lote=lote_id,
        leidas=meta["leidas"],
        validas=meta["validas"],
        rechazadas=meta["rechazadas"],
        aplicadas=meta["aplicadas"],
        particiones=len(particiones),
    )


def publicar_lote(
    lote_id: str,
    rutas: Rutas,
    spark: SparkSession,
    dry_run: bool = False,
) -> salida.Resultado:
    """Req: E2-8/CA4 — publica o valida un preparado sin dejar parciales visibles."""
    with registro.cerrojo(rutas):
        return _publicar(lote_id, rutas, spark, dry_run)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jobs.publicacion.publicar", description=__doc__
    )
    parser.add_argument("--lote", required=True, help="lote preparado por transformación")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="valida el preparado sin tocar hechos, dimensiones ni registro",
    )
    args = parser.parse_args(argv)
    rutas = Rutas.desde_entorno()
    spark = None
    try:
        rutas.preparar()
        spark = spark_comun.sesion_prueba("medicitas-publicacion")
        resultado = publicar_lote(args.lote, rutas, spark, dry_run=args.dry_run)
    except ValueError as exc:
        print(f"{UNIDAD}: {type(exc).__name__}: {exc}", file=sys.stderr)
        resultado = salida.error(
            UNIDAD,
            f"{type(exc).__name__}: {exc}",
            lote=args.lote,
            estado="validacion",
        )
    except Exception as exc:  # noqa: BLE001 - E0-4 exige distinguir infraestructura
        print(f"{UNIDAD}: {type(exc).__name__}: {exc}", file=sys.stderr)
        resultado = salida.error(UNIDAD, f"{type(exc).__name__}: {exc}", lote=args.lote)
    finally:
        if spark is not None:
            spark.stop()
    resultado.imprimir()
    return resultado.codigo()


if __name__ == "__main__":
    raise SystemExit(main())

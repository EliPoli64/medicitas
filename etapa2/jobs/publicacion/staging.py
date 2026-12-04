"""Preparado, validación y staging de la publicación (CR-7)."""
from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from functools import reduce
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType,
    DateType,
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from jobs.comun.volumenes import Rutas
from jobs.publicacion import registro
from jobs.transformacion import particiones as particiones_hecho

ESTADOS = ("reservada", "atendida", "ausente", "cancelada", "reprogramada")
DIMS = ("dim_fecha", "dim_clinica", "dim_servicio", "dim_profesional")


class PreparadoInvalido(ValueError):
    """El preparado no cumple el contrato o no puede publicarse sin ambigüedad."""


ESQUEMA_HECHO = StructType(
    [
        StructField("cita_sk", StringType()),
        StructField("cita_id", StringType()),
        StructField("clinica_id", StringType()),
        StructField("clinica_sk", StringType()),
        StructField("profesional_sk", StringType()),
        StructField("servicio_sk", StringType()),
        StructField("fecha_creacion_sk", IntegerType()),
        StructField("fecha_atencion_sk", IntegerType()),
        StructField("cita_origen_id", StringType()),
        StructField("estado", StringType()),
        StructField("version_aplicada", LongType()),
        StructField("creado_en", TimestampType()),
        StructField("inicio", TimestampType()),
        StructField("fin", TimestampType()),
        StructField("duracion_minutos", LongType()),
        StructField("horas_anticipacion", DoubleType()),
        StructField("anio", IntegerType()),
        StructField("mes", IntegerType()),
    ]
)
ESQUEMA_DIM_FECHA = StructType(
    [
        StructField("fecha_sk", IntegerType()),
        StructField("fecha", DateType()),
        StructField("anio", IntegerType()),
        StructField("mes", IntegerType()),
        StructField("trimestre", IntegerType()),
        StructField("dia_semana", IntegerType()),
        StructField("es_fin_semana", BooleanType()),
    ]
)
ESQUEMA_DIM_CLINICA = StructType(
    [
        StructField("clinica_sk", StringType()),
        StructField("clinica_id", StringType()),
        StructField("identificador", StringType()),
        StructField("nombre", StringType()),
    ]
)
ESQUEMA_DIM_SERVICIO = StructType(
    [
        StructField("servicio_sk", StringType()),
        StructField("servicio_id", StringType()),
        StructField("clinica_id", StringType()),
        StructField("nombre", StringType()),
        StructField("duracion_minutos", LongType()),
        StructField("especialidad", StringType()),
    ]
)
ESQUEMA_DIM_PROFESIONAL = StructType(
    [
        StructField("profesional_sk", StringType()),
        StructField("profesional_id", StringType()),
        StructField("clinica_id", StringType()),
        StructField("especialidad", StringType()),
        StructField("vigente_desde", TimestampType()),
        StructField("vigente_hasta", TimestampType()),
        StructField("es_actual", BooleanType()),
    ]
)
ESQUEMA_ULTIMA_CARGA = StructType(
    [
        StructField("lote_id", StringType()),
        StructField("completado_en", TimestampType()),
        StructField("leidas", LongType()),
        StructField("validas", LongType()),
        StructField("rechazadas", LongType()),
        StructField("aplicadas", LongType()),
    ]
)
ESQUEMA_ESTADO_PUBLICACION = StructType(
    [
        StructField("estado", StringType()),
        StructField("publicacion_id", StringType()),
        StructField("generacion", LongType()),
        StructField("actualizado_en", TimestampType()),
    ]
)
ESQUEMAS = {
    "hechos": ESQUEMA_HECHO,
    "dim_fecha": ESQUEMA_DIM_FECHA,
    "dim_clinica": ESQUEMA_DIM_CLINICA,
    "dim_servicio": ESQUEMA_DIM_SERVICIO,
    "dim_profesional": ESQUEMA_DIM_PROFESIONAL,
}
COLUMNAS_HECHO = [campo.name for campo in ESQUEMA_HECHO.fields]
_COLUMNAS = {
    "hechos": COLUMNAS_HECHO,
    "dim_fecha": [campo.name for campo in ESQUEMA_DIM_FECHA.fields],
    "dim_clinica": [campo.name for campo in ESQUEMA_DIM_CLINICA.fields],
    "dim_servicio": [campo.name for campo in ESQUEMA_DIM_SERVICIO.fields],
    "dim_profesional": [campo.name for campo in ESQUEMA_DIM_PROFESIONAL.fields],
}
_CLAVES_DIM = {
    "dim_clinica": ("clinica_sk",),
    "dim_servicio": ("servicio_sk",),
    "dim_profesional": ("profesional_sk",),
    "dim_fecha": ("fecha_sk",),
}


def _validar_esquema(nombre: str, datos: DataFrame) -> None:
    actuales = {campo.name: campo.dataType for campo in datos.schema.fields}
    esperado = {campo.name: campo.dataType for campo in ESQUEMAS[nombre].fields}
    if set(actuales) != set(esperado):
        raise PreparadoInvalido(
            f"{nombre}: columnas {sorted(actuales)} != {sorted(esperado)}"
        )
    incorrectos = [
        f"{campo}: {actuales[campo].simpleString()} != {tipo.simpleString()}"
        for campo, tipo in esperado.items()
        if actuales[campo] != tipo
    ]
    if incorrectos:
        raise PreparadoInvalido(f"{nombre}: tipos incorrectos {incorrectos}")


def _nulos(datos: DataFrame, columnas: list[str]) -> int:
    condicion = F.lit(False)
    for columna in columnas:
        condicion = condicion | F.col(columna).isNull()
    return int(datos.filter(condicion).limit(1).count())


def _duplicadas(datos: DataFrame, columnas: list[str]) -> int:
    return int(
        datos.groupBy(*columnas)
        .count()
        .filter(F.col("count") > 1)
        .limit(1)
        .count()
    )


def validar_hechos(hechos: DataFrame) -> None:
    """Req: E2-7/E2-8 — unicidad, obligatorios y partición coherente."""
    _validar_esquema("hechos", hechos)
    obligatorias = [
        "cita_sk",
        "cita_id",
        "clinica_id",
        "clinica_sk",
        "profesional_sk",
        "servicio_sk",
        "fecha_creacion_sk",
        "fecha_atencion_sk",
        "estado",
        "version_aplicada",
        "creado_en",
        "inicio",
        "anio",
        "mes",
    ]
    if _nulos(hechos, obligatorias):
        raise PreparadoInvalido("hechos: campos obligatorios nulos")
    if hechos.filter(F.col("version_aplicada") <= 0).limit(1).count():
        raise PreparadoInvalido("hechos: version_aplicada debe ser positiva")
    if hechos.filter(~F.col("estado").isin(*ESTADOS)).limit(1).count():
        raise PreparadoInvalido("hechos: estado fuera del contrato")
    if _duplicadas(hechos, ["clinica_id", "cita_id"]):
        raise PreparadoInvalido("hechos: (clinica_id, cita_id) repetido")
    if _duplicadas(hechos, ["cita_sk"]):
        raise PreparadoInvalido("hechos: cita_sk repetida")
    mal_particionada = hechos.filter(
        (F.year("inicio") != F.col("anio")) | (F.month("inicio") != F.col("mes"))
    )
    if mal_particionada.limit(1).count():
        raise PreparadoInvalido("hechos: anio/mes no corresponde a inicio en Costa Rica")


def validar_dimensiones(dims: dict[str, DataFrame]) -> None:
    if set(dims) != set(DIMS):
        raise PreparadoInvalido(f"faltan dimensiones: {sorted(set(DIMS) - set(dims))}")
    for nombre in DIMS:
        _validar_esquema(nombre, dims[nombre])
        claves = list(_CLAVES_DIM[nombre])
        if _nulos(dims[nombre], claves):
            raise PreparadoInvalido(f"{nombre}: clave nula")
        if _duplicadas(dims[nombre], claves):
            raise PreparadoInvalido(f"{nombre}: clave repetida")
    if dims["dim_fecha"].count() != 1461:
        raise PreparadoInvalido("dim_fecha: debe cubrir 2024-01-01..2027-12-31")
    if dims["dim_profesional"].filter(F.col("vigente_desde").isNull()).limit(1).count():
        raise PreparadoInvalido("dim_profesional: vigente_desde nulo")


def validar_referencias(hechos: DataFrame, dims: dict[str, DataFrame]) -> None:
    """Req: E2-7 — ninguna clave del hecho queda sin dimensión."""
    referencias = (
        ("clinica_sk", "dim_clinica", "clinica_sk"),
        ("servicio_sk", "dim_servicio", "servicio_sk"),
        ("profesional_sk", "dim_profesional", "profesional_sk"),
        ("fecha_creacion_sk", "dim_fecha", "fecha_sk"),
        ("fecha_atencion_sk", "dim_fecha", "fecha_sk"),
    )
    for clave_hecho, dimension, clave_dim in referencias:
        faltan = (
            hechos.select(F.col(clave_hecho).alias("_clave"))
            .distinct()
            .join(
                dims[dimension].select(F.col(clave_dim).alias("_clave")).distinct(),
                "_clave",
                "left_anti",
            )
            .limit(1)
            .count()
        )
        if faltan:
            raise PreparadoInvalido(
                f"hechos.{clave_hecho} sin referencia en {dimension}"
            )


def leer_preparado(
    lote_id: str, rutas: Rutas, spark: SparkSession
) -> tuple[dict, dict[str, DataFrame]]:
    """Req: E2-4/E2-8 — lee el contrato que dejó CR-6, sin confiar en su nombre."""
    raiz = rutas.estado / "preparados" / lote_id
    if not raiz.is_dir():
        raise PreparadoInvalido(f"{raiz}: no existe el preparado")
    try:
        meta = registro.leer_json(raiz / "_PREPARADO.json")
    except registro.EstadoPublicacionInvalido as exc:
        raise PreparadoInvalido(str(exc)) from exc
    if not isinstance(meta, dict):
        raise PreparadoInvalido(f"{raiz}: falta _PREPARADO.json")
    if meta.get("loteId") != lote_id:
        raise PreparadoInvalido(
            f"preparado loteId={meta.get('loteId')!r}, esperado {lote_id!r}"
        )
    for campo in ("leidas", "validas", "rechazadas", "aplicadas", "particiones"):
        valor = meta.get(campo)
        if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
            raise PreparadoInvalido(f"_PREPARADO.json: {campo} inválido")
    if meta["leidas"] != meta["validas"] + meta["rechazadas"]:
        raise PreparadoInvalido("_PREPARADO.json: leidas != validas + rechazadas")
    if meta["aplicadas"] > meta["validas"]:
        raise PreparadoInvalido("_PREPARADO.json: aplicadas > validas")

    tablas: dict[str, DataFrame] = {}
    for nombre in ("hechos", *DIMS):
        ruta = raiz / nombre
        if not ruta.is_dir():
            raise PreparadoInvalido(f"{raiz}: falta {nombre}/")
        try:
            tablas[nombre] = spark.read.parquet(str(ruta))
        except Exception as exc:  # noqa: BLE001 - Parquet ilegible es validación
            raise PreparadoInvalido(f"{ruta}: Parquet ilegible ({exc})") from exc
        _validar_esquema(nombre, tablas[nombre])
    if tablas["hechos"].count() != meta["aplicadas"]:
        raise PreparadoInvalido(
            f"hechos={tablas['hechos'].count()} != aplicadas={meta['aplicadas']}"
        )
    return meta, tablas


def particiones_afectadas(
    hechos: DataFrame, publicados: DataFrame | None
) -> list[tuple[int, int]]:
    """Req: E2-8 — origen y destino de las claves del lote."""
    referencia = publicados if publicados is not None else hechos.limit(0)
    filas = particiones_hecho.particiones_afectadas(hechos, referencia).collect()
    return sorted((int(fila.anio), int(fila.mes)) for fila in filas)


def _sustituir_directorio(temporal: Path, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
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


def _recuperar_particion(destino: Path) -> None:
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


def recuperar_respaldos(warehouse: Path) -> list[Path]:
    """Recupera particiones cuyo rename quedó interrumpido antes de leerlas."""
    raiz = warehouse / "hecho_cita"
    respaldos = list(raiz.glob("anio=*/.mes=*.anterior-*"))
    recuperados: list[Path] = []
    vistos: set[Path] = set()
    for respaldo in respaldos:
        nombre = respaldo.name[1:].split(".anterior-", 1)[0]
        destino = respaldo.parent / nombre
        if destino in vistos:
            continue
        vistos.add(destino)
        _recuperar_particion(destino)
        recuperados.append(destino)
    return recuperados


def construir_staging(
    spark: SparkSession,
    rutas: Rutas,
    publicacion_id: str,
    hechos: DataFrame,
    dims: dict[str, DataFrame],
    particiones: list[tuple[int, int]],
) -> Path:
    """Req: E2-8 — arma cada partición completa y la valida antes de publicar."""
    raiz = rutas.warehouse / "_publicacion" / publicacion_id
    if raiz.exists():
        shutil.rmtree(raiz)
    raiz.mkdir(parents=True, exist_ok=True)
    if not particiones:
        return raiz

    claves = hechos.select("clinica_id", "cita_id")
    partes: list[DataFrame] = []
    for anio, mes in particiones:
        nuevos = hechos.filter(
            (F.col("anio") == anio) & (F.col("mes") == mes)
        ).select(*COLUMNAS_HECHO)
        visible = rutas.warehouse / "hecho_cita" / f"anio={anio}" / f"mes={mes}"
        if visible.is_dir():
            leidos = spark.read.parquet(str(visible))
            for columna, valor in (("anio", anio), ("mes", mes)):
                if columna not in leidos.columns:
                    leidos = leidos.withColumn(columna, F.lit(valor))
            anteriores = (
                leidos.select(*COLUMNAS_HECHO)
                .join(claves, ["clinica_id", "cita_id"], "left_anti")
            )
            partes.append(anteriores.unionByName(nuevos))
        else:
            partes.append(nuevos)

    completas = reduce(DataFrame.unionByName, partes)
    validar_hechos(completas)
    validar_referencias(completas, dims)
    esperadas = completas.count()
    completas.write.mode("overwrite").partitionBy("anio", "mes").parquet(str(raiz))

    escritas = spark.read.parquet(str(raiz))
    validar_hechos(escritas)
    validar_referencias(escritas, dims)
    if escritas.count() != esperadas:
        raise PreparadoInvalido("staging: el conteo escrito no coincide")
    return raiz


def aplicar_dimensiones(rutas: Rutas, dims: dict[str, DataFrame]) -> None:
    """Req: E2-7 — dimensiones completas con claves estables, por rename."""
    for nombre in DIMS:
        destino = rutas.warehouse / nombre
        temporal = destino.with_name(f".{nombre}.nuevo-{uuid.uuid4().hex}")
        dims[nombre].write.mode("overwrite").parquet(str(temporal))
        _sustituir_directorio(temporal, destino)


def aplicar_particiones(
    raiz_staging: Path,
    warehouse: Path,
    particiones: list[tuple[int, int]],
    al_completar=None,
) -> None:
    """Req: E2-8 — sustituye solo las particiones afectadas, una por una."""
    for anio, mes in particiones:
        origen = raiz_staging / f"anio={anio}" / f"mes={mes}"
        destino = warehouse / "hecho_cita" / f"anio={anio}" / f"mes={mes}"
        _recuperar_particion(destino)
        if origen.is_dir():
            _sustituir_directorio(origen, destino)
        else:
            # La partición quedó vacía: las claves se movieron y no había ajenas.
            shutil.rmtree(destino, ignore_errors=True)
        if al_completar is not None:
            al_completar(anio, mes)


def aplicar_ultima_carga(rutas: Rutas, spark: SparkSession, fila: tuple) -> None:
    destino = rutas.warehouse / "ultima_carga"
    temporal = destino.with_name(f".ultima_carga.nuevo-{uuid.uuid4().hex}")
    spark.createDataFrame([fila], schema=ESQUEMA_ULTIMA_CARGA).write.mode(
        "overwrite"
    ).parquet(str(temporal))
    _sustituir_directorio(temporal, destino)


def aplicar_estado_publicacion(
    rutas: Rutas,
    spark: SparkSession,
    estado: str,
    publicacion_id: str,
    generacion: int,
) -> None:
    """Req: E2-8/CA4 — barrera visible para Superset durante la publicación.

    ``pendiente`` se escribe antes de tocar dimensiones o particiones y
    ``completo`` al final. Los datasets virtuales del tablero exigen
    ``completo``; así una publicación interrumpida no sirve mezclas.
    """
    if estado not in ("pendiente", "completo"):
        raise ValueError(f"estado de publicación inválido: {estado!r}")
    destino = rutas.warehouse / "estado_publicacion"
    temporal = destino.with_name(f".estado_publicacion.nuevo-{uuid.uuid4().hex}")
    fila = (
        estado,
        publicacion_id,
        int(generacion),
        datetime.now(timezone.utc).replace(tzinfo=None),
    )
    spark.createDataFrame([fila], schema=ESQUEMA_ESTADO_PUBLICACION).write.mode(
        "overwrite"
    ).parquet(str(temporal))
    _sustituir_directorio(temporal, destino)


def limpiar_staging(raiz: Path) -> None:
    shutil.rmtree(raiz, ignore_errors=True)
    if raiz.parent.is_dir() and not any(raiz.parent.iterdir()):
        raiz.parent.rmdir()

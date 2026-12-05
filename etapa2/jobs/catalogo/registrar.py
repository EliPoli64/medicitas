"""DDL y registro de particiones del catálogo Hive (CR-8, E2-7).

Las tablas son EXTERNAL y apuntan al volumen Parquet que publica CR-7. El DDL
vive en ``etapa2/ddl/`` y se aplica con ``${ETL_WAREHOUSE_DIR}`` sustituido por
la ruta real. Compose fija ``HIVE_METASTORE_URI`` para usar el Metastore
compartido; sin esa variable se asume ``thrift://hive-metastore:9083`` (solo
resuelve dentro de la red de Compose). Para un catálogo Derby local de pruebas,
define ``ETL_METASTORE_DIR``.

Uso::

    python -m jobs.catalogo.registrar [--particiones 2026-10,2026-11]

Sin ``--particiones`` se ejecuta ``MSCK REPAIR TABLE``; con la opción se
registran solo esas particiones mediante ``ALTER TABLE ... ADD IF NOT EXISTS``.
Ambas formas son idempotentes y se pueden repetir tras cada publicación.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

from jobs.comun import salida
from jobs.comun import spark as spark_comun
from jobs.comun.volumenes import Rutas

UNIDAD = "catalogo"
DDL = Path(__file__).resolve().parents[2] / "ddl"
TABLAS = (
    "hecho_cita",
    "dim_fecha",
    "dim_clinica",
    "dim_servicio",
    "dim_profesional",
    "ultima_carga",
    "estado_publicacion",
)
_BASE_DATOS = "analitica"


class CatalogoInvalido(ValueError):
    """El DDL o las particiones no se pueden aplicar sin ambigüedad."""


def sentencias(nombre: str, rutas: Rutas) -> list[str]:
    """Lee un archivo DDL y devuelve sus sentencias con la ruta sustituida."""
    ruta = DDL / nombre
    if not ruta.is_file():
        raise CatalogoInvalido(f"{ruta}: no existe el DDL")
    texto = ruta.read_text(encoding="utf-8").replace(
        "${ETL_WAREHOUSE_DIR}", str(rutas.warehouse)
    )
    lineas = [
        linea for linea in texto.splitlines() if not linea.strip().startswith("--")
    ]
    return [
        parte.strip()
        for parte in "\n".join(lineas).split(";")
        if parte.strip()
    ]


def _ubicacion_actual(spark: SparkSession, tabla: str) -> str | None:
    """LOCATION registrada en el catálogo, o None si la tabla no existe."""
    try:
        ddl = spark.sql(f"SHOW CREATE TABLE {_BASE_DATOS}.{tabla}").first()[0]
    except Exception:
        return None
    coincide = re.search(r"LOCATION\s+'([^']+)'", ddl)
    return coincide.group(1) if coincide else None


def _normalizar_ubicacion(valor: str) -> str:
    valor = valor.strip()
    for prefijo in ("file:", "file://"):
        if valor.startswith(prefijo):
            valor = valor[len(prefijo) :]
    return valor.rstrip("/")


def _corregir_ubicaciones(spark: SparkSession, rutas: Rutas) -> None:
    """Borra tablas externas cuyo LOCATION no es el del warehouse actual.

    ``CREATE ... IF NOT EXISTS`` no mueve una tabla que ya existía con otra
    ruta (p. ej. el layout de la fixture). Borrar la tabla externa no borra los
    Parquet: el DDL se vuelve a aplicar con la ruta correcta.
    """
    for tabla in TABLAS:
        actual = _ubicacion_actual(spark, tabla)
        if actual is None:
            continue
        esperada = str(rutas.warehouse / tabla)
        if _normalizar_ubicacion(actual) != _normalizar_ubicacion(esperada):
            spark.sql(f"DROP TABLE IF EXISTS {_BASE_DATOS}.{tabla}")


def aplicar_ddl(spark: SparkSession, rutas: Rutas) -> None:
    """Req: E2-7 — crea base, tablas externas y esquemas de forma idempotente."""
    # Hive valida el LOCATION al crear la tabla externa: el directorio debe
    # existir. publicar ya escribe los suyos; esto cubre estado/catálogo vacío.
    for tabla in TABLAS:
        (rutas.warehouse / tabla).mkdir(parents=True, exist_ok=True)
    _corregir_ubicaciones(spark, rutas)
    for sql in sentencias("01_metastore.sql", rutas):
        spark.sql(sql)


def _literal(valor: Path) -> str:
    return str(valor).replace("'", "''")


def registrar_particiones(
    spark: SparkSession,
    rutas: Rutas,
    particiones: list[tuple[int, int]] | None = None,
) -> None:
    """Req: E2-8/E2-7 — publica las particiones visibles sin duplicarlas."""
    if not particiones:
        for sql in sentencias("02_particiones.sql", rutas):
            spark.sql(sql)
        return
    for anio, mes in sorted(set(particiones)):
        ubicacion = (
            rutas.warehouse / "hecho_cita" / f"anio={anio}" / f"mes={mes}"
        )
        if not ubicacion.is_dir():
            spark.sql(
                "ALTER TABLE analitica.hecho_cita "
                f"DROP IF EXISTS PARTITION (anio={int(anio)}, mes={int(mes)})"
            )
            continue
        spark.sql(
            "ALTER TABLE analitica.hecho_cita "
            f"ADD IF NOT EXISTS PARTITION (anio={int(anio)}, mes={int(mes)}) "
            f"LOCATION '{_literal(ubicacion)}'"
        )


def verificar(spark: SparkSession) -> None:
    """Req: E2-7 — todas las tablas del contrato existen en el catálogo."""
    faltan = [
        tabla
        for tabla in TABLAS
        if not spark.catalog.tableExists(f"{_BASE_DATOS}.{tabla}")
    ]
    if faltan:
        raise CatalogoInvalido(f"faltan tablas en {_BASE_DATOS}: {faltan}")


def registrar(rutas: Rutas, spark: SparkSession) -> salida.Resultado:
    """Aplica DDL y registra las particiones ya publicadas."""
    if not (rutas.warehouse / "hecho_cita").is_dir():
        raise CatalogoInvalido("no hay hechos publicados: ejecute primero publicar")
    aplicar_ddl(spark, rutas)
    registrar_particiones(spark, rutas)
    verificar(spark)
    particiones = spark.sql("SHOW PARTITIONS analitica.hecho_cita").count()
    return salida.Resultado(
        unidad=UNIDAD,
        aplicadas=len(TABLAS),
        particiones=particiones,
        detalle=f"{len(TABLAS)} tablas externas en {_BASE_DATOS}",
    )


def _particiones(texto: str) -> list[tuple[int, int]]:
    resultado: list[tuple[int, int]] = []
    for trozo in texto.split(","):
        if not (coincide := re.fullmatch(r"\s*(\d{4})-(\d{1,2})\s*", trozo)):
            raise CatalogoInvalido(f"partición inválida: {trozo!r}")
        anio, mes = (int(valor) for valor in coincide.groups())
        if not 1 <= mes <= 12:
            raise CatalogoInvalido(f"mes inválido: {trozo!r}")
        resultado.append((anio, mes))
    return resultado


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobs.catalogo.registrar", description=__doc__)
    parser.add_argument(
        "--particiones",
        help="lista anio-mes separada por comas; sin ella se usa MSCK REPAIR",
    )
    args = parser.parse_args(argv)
    rutas = Rutas.desde_entorno()
    spark = None
    try:
        rutas.preparar()
        particiones = (
            _particiones(args.particiones) if args.particiones else None
        )
        spark = spark_comun.sesion_desde_warehouse(
            rutas.warehouse, "medicitas-catalogo"
        )
        if particiones:
            aplicar_ddl(spark, rutas)
            registrar_particiones(spark, rutas, particiones)
            verificar(spark)
            resultado = salida.Resultado(
                unidad=UNIDAD,
                aplicadas=len(TABLAS),
                particiones=len(particiones),
                detalle=f"{len(TABLAS)} tablas externas en {_BASE_DATOS}",
            )
        else:
            resultado = registrar(rutas, spark)
    except ValueError as exc:
        print(f"{UNIDAD}: {type(exc).__name__}: {exc}", file=sys.stderr)
        resultado = salida.error(
            UNIDAD,
            f"{type(exc).__name__}: {exc}",
            estado="validacion",
        )
    except Exception as exc:  # noqa: BLE001 - E0-4 distingue infraestructura
        print(f"{UNIDAD}: {type(exc).__name__}: {exc}", file=sys.stderr)
        resultado = salida.error(UNIDAD, f"{type(exc).__name__}: {exc}")
    finally:
        if spark is not None:
            spark.stop()
    resultado.imprimir()
    return resultado.codigo()


if __name__ == "__main__":
    raise SystemExit(main())

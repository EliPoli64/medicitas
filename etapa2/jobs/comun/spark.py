"""Acceso al OLTP por JDBC y sesión de Spark (E0-5, E2-1, E2-9).

La URL y las credenciales del driver se calculan aquí una sola vez: el
extractor, el candado de lectura y cualquier lectura compartida usan la misma
regla. La extracción guarda timestamps en UTC; el «mes de atención programada»
de los indicadores se calcula en ``America/Costa_Rica``. Las particiones de
shuffle se limitan porque la pila corre en una máquina, no en un clúster.

El runtime canónico es Docker (Linux). En el host, las pruebas PySpark pueden
omitirse si no hay Java/PySpark; no se pide winutils.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from urllib.parse import unquote, urlsplit

DRIVER_JDBC = "org.postgresql.Driver"
_ZONA_NEGOCIO = "America/Costa_Rica"


def jdbc_url(dsn: str) -> str:
    """Traduce ``postgres://u:p@host:5432/db`` a la URL del driver JDBC."""
    partes = urlsplit(dsn)
    if partes.scheme not in ("postgres", "postgresql"):
        raise ValueError(f"DSN no soportado: {partes.scheme!r}")
    if not partes.hostname:
        raise ValueError("DSN sin host")
    puerto = f":{partes.port}" if partes.port else ":5432"
    base = (partes.path or "/").lstrip("/") or "postgres"
    return f"jdbc:postgresql://{partes.hostname}{puerto}/{base}"


def credenciales(dsn: str) -> tuple[str, str]:
    partes = urlsplit(dsn)
    if partes.username is None:
        raise ValueError("DSN sin usuario")
    return unquote(partes.username), unquote(partes.password or "")


def propiedades(dsn: str) -> dict[str, str]:
    usuario, clave = credenciales(dsn)
    return {"user": usuario, "password": clave, "driver": DRIVER_JDBC}


def runtime_listo() -> bool:
    """True si el proceso actual puede crear una SparkSession (p. ej. en Docker)."""
    if not shutil.which("java"):
        return False
    try:
        import pyspark  # noqa: F401
    except ImportError:
        return False
    return True


# Nombre anterior usado por indicadores; alias estable.
hadoop_listo = runtime_listo


def _builder(app: str, zona: str, master: str):
    from pyspark.sql import SparkSession  # noqa: PLC0415

    b = (
        SparkSession.builder.appName(app)
        .master(master)
        .config("spark.sql.session.timeZone", zona)
        .config("spark.sql.shuffle.partitions", os.environ.get("SPARK_SHUFFLE_PARTITIONS", "8"))
        .config("spark.ui.enabled", os.environ.get("SPARK_UI_ENABLED", "false"))
        # E0-4: stdout de los CLI es una sola línea JSON; la barra de progreso
        # de Spark la ensucia y rompe el XCom del DAG (lección I-2).
        .config("spark.ui.showConsoleProgress", "false")
    )
    jars = os.environ.get("SPARK_JARS", "").strip()
    if jars:
        b = (
            b.config("spark.jars", jars)
            .config("spark.driver.extraClassPath", jars)
            .config("spark.executor.extraClassPath", jars)
        )
    return b


def sesion(app: str = "medicitas-etl"):
    """SparkSession local UTC (extracción). Import perezoso: el gate no exige Spark."""
    return _builder(
        app, "UTC", os.environ.get("SPARK_MASTER", "local[2]")
    ).getOrCreate()


def sesion_prueba(app: str = "medicitas-indicadores"):
    """Req: E2-9 — sesión local con zona de negocio (Costa Rica) para indicadores."""
    return (
        _builder(app, _ZONA_NEGOCIO, os.environ.get("SPARK_MASTER", "local[1]"))
        .config("spark.driver.host", os.environ.get("SPARK_DRIVER_HOST", "127.0.0.1"))
        .getOrCreate()
    )


def _catalogo(builder, warehouse_dir: Path):
    """Req: E2-7 — Thrift compartido; Derby solo si se pide explícitamente."""
    uri = os.environ.get("HIVE_METASTORE_URI", "").strip()
    if not uri and not os.environ.get("ETL_METASTORE_DIR"):
        metastore = os.environ.get("E2_METASTORE_HOST", "hive-metastore")
        uri = f"thrift://{metastore}:9083"
    if uri:
        return builder.config("spark.hadoop.hive.metastore.uris", uri).config(
            "hive.metastore.uris", uri
        ).config("spark.sql.warehouse.dir", str(warehouse_dir))
    derby = Path(
        os.environ.get(
            "ETL_METASTORE_DIR", str(warehouse_dir / "_metastore_db")
        )
    )
    # Derby crea el directorio de la base; solo aseguramos su padre.
    derby.parent.mkdir(parents=True, exist_ok=True)
    return builder.config("spark.sql.warehouse.dir", str(warehouse_dir)).config(
        "javax.jdo.option.ConnectionURL",
        f"jdbc:derby:;databaseName={derby};create=true",
    )


def publicacion_pendiente(warehouse_dir: Path) -> bool:
    """Req: E2-8 — el warehouse no se lee mientras haya una publicación abierta."""
    estado = Path(
        os.environ.get("ETL_ESTADO_DIR", str(warehouse_dir / "_estado"))
    )
    return (estado / "publicacion.pendiente.json").is_file()


def sesion_desde_warehouse(warehouse_dir: Path, app: str = "medicitas-indicadores"):
    """Req: E2-9/E2-7/E2-8 — warehouse, Metastore y bloqueo de publicación."""
    if publicacion_pendiente(warehouse_dir):
        raise RuntimeError(
            "warehouse bloqueado: hay una publicación pendiente o en recuperación"
        )
    builder = _builder(
        app, _ZONA_NEGOCIO, os.environ.get("SPARK_MASTER", "local[1]")
    ).config("spark.driver.host", os.environ.get("SPARK_DRIVER_HOST", "127.0.0.1"))
    return _catalogo(builder, warehouse_dir).enableHiveSupport().getOrCreate()


def leer_jdbc(spark, dsn: str, consulta: str, alias: str):
    """Lee una consulta del OLTP por JDBC; el esquema lo fija quien la escribe."""
    return spark.read.jdbc(
        url=jdbc_url(dsn), table=f"({consulta}) AS {alias}", properties=propiedades(dsn)
    )

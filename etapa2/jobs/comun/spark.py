"""Acceso al OLTP por JDBC y sesión de Spark (E0-5, E2-1).

La URL y las credenciales del driver se calculan aquí una sola vez: el
extractor, el candado de lectura y cualquier lectura compartida usan la misma
regla. Todo se guarda en UTC; el «mes de atención programada» se calcula
después en ``America/Costa_Rica``. Las particiones de shuffle se limitan porque
la pila corre en una máquina, no en un clúster.
"""

from __future__ import annotations

import os
from urllib.parse import unquote, urlsplit

DRIVER_JDBC = "org.postgresql.Driver"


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


def sesion(app: str = "medicitas-etl"):
    """SparkSession local y determinista (import perezoso: el gate no exige Spark)."""
    from pyspark.sql import SparkSession  # noqa: PLC0415 - dependencia opcional del job

    return (
        SparkSession.builder.appName(app)
        .master(os.environ.get("SPARK_MASTER", "local[2]"))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", os.environ.get("SPARK_SHUFFLE_PARTITIONS", "8"))
        .config("spark.ui.enabled", os.environ.get("SPARK_UI_ENABLED", "false"))
        .getOrCreate()
    )


def leer_jdbc(spark, dsn: str, consulta: str, alias: str):
    """Lee una consulta del OLTP por JDBC; el esquema lo fija quien la escribe."""
    return spark.read.jdbc(
        url=jdbc_url(dsn), table=f"({consulta}) AS {alias}", properties=propiedades(dsn)
    )

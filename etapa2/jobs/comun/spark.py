"""SparkSession local para pruebas y verificación de indicadores."""
from __future__ import annotations

import os
import platform
import tempfile
from pathlib import Path

from pyspark.sql import SparkSession

_ZONA = "America/Costa_Rica"
_ETAPA2 = Path(__file__).resolve().parents[2]


def _preparar_hadoop_windows() -> bool:
    """winutils evita fallos de spark.sql en Windows (HADOOP_HOME)."""
    if platform.system() != "Windows":
        return True
    if os.environ.get("HADOOP_HOME"):
        return True
    home = _ETAPA2 / "tools" / "hadoop"
    if (home / "bin" / "winutils.exe").is_file():
        os.environ["HADOOP_HOME"] = str(home)
        os.environ["hadoop.home.dir"] = str(home)
        return True
    return False


def hadoop_listo() -> bool:
    """Req: E2-9 — Java + (en Windows) HADOOP_HOME con winutils."""
    import shutil

    if not shutil.which("java"):
        return False
    if platform.system() == "Windows" and not _preparar_hadoop_windows():
        return False
    _preparar_hadoop_windows()
    return True


def sesion_prueba(app: str = "medicitas-indicadores") -> SparkSession:
    """Req: E2-9 — sesión local con zona horaria de negocio (Costa Rica).

    Las tablas E0-3 de prueba se publican como vistas en `fixture.publicar_control`.
    """
    _preparar_hadoop_windows()
    return (
        SparkSession.builder.master("local[1]")
        .appName(app)
        .config("spark.sql.session.timeZone", _ZONA)
        .config("spark.ui.enabled", "false")
        .config("spark.driver.host", "127.0.0.1")
        .getOrCreate()
    )


def sesion_desde_warehouse(warehouse_dir: Path, app: str = "medicitas-indicadores") -> SparkSession:
    """Req: E2-9 — sesión apuntando al warehouse publicado."""
    return (
        SparkSession.builder.master("local[1]")
        .appName(app)
        .config("spark.sql.session.timeZone", _ZONA)
        .config("spark.ui.enabled", "false")
        .config("spark.sql.warehouse.dir", str(warehouse_dir))
        .config("spark.driver.host", "127.0.0.1")
        .enableHiveSupport()
        .getOrCreate()
    )
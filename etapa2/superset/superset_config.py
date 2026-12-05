"""Metadatos de Superset en el volumen mc_superset. Sin secretos en el repo."""
import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]
SQLALCHEMY_DATABASE_URI = "sqlite:////data/superset/superset.db"
SQLALCHEMY_ENGINE_OPTIONS = {
    "connect_args": {"check_same_thread": False, "timeout": 60},
}
# Sin caché de consultas: tras publicar, el dashboard lee Hive. Ver docs/etapa2/superset/superset.md.
CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}
DATA_CACHE_CONFIG = {"CACHE_TYPE": "NullCache"}

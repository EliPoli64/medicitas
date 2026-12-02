"""Metadatos de Superset en el volumen mc_superset. Sin secretos en el repo."""
import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]
SQLALCHEMY_DATABASE_URI = "sqlite:////data/superset/superset.db"
SQLALCHEMY_ENGINE_OPTIONS = {
    "connect_args": {"check_same_thread": False, "timeout": 60},
}

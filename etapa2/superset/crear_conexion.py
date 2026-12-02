"""Crea la base Hive `analitica` y la conexión homónima en Superset. Idempotente."""
from __future__ import annotations

import sys
import time

URI = "hive://hive@spark-thrift:10000/analitica"
NOMBRE = "analitica"
# shortcut: base vacía en /tmp del metastore para que el driver haga USE;
# U4 puede DROP DATABASE analitica y crearla en el warehouse.
_DDL = "CREATE DATABASE IF NOT EXISTS analitica LOCATION '/tmp/analitica'"
_REINTENTO = ("Connection refused", "TTransportException", "timed out", "ECONNREFUSED")


def _asegurar_base() -> None:
    from pyhive import hive

    ultimo = "sin intento"
    fin = time.time() + 90
    while True:
        try:
            conn = hive.connect(
                host="spark-thrift",
                port=10000,
                username="hive",
                database="default",
                auth="NONE",
            )
            try:
                conn.cursor().execute(_DDL)
            finally:
                conn.close()
            return
        except Exception as exc:
            ultimo = f"{type(exc).__name__}: {exc}"
            if time.time() >= fin or not any(marca in ultimo for marca in _REINTENTO):
                raise SystemExit(f"analitica: {ultimo}") from exc
            time.sleep(3)


def _registrar() -> None:
    from superset.app import create_app

    app = create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database

        fila = db.session.query(Database).filter_by(database_name=NOMBRE).one_or_none()
        if fila is None:
            fila = Database(database_name=NOMBRE)
            db.session.add(fila)
        fila.sqlalchemy_uri = URI
        db.session.commit()


def main() -> None:
    _asegurar_base()
    _registrar()
    print(f"bootstrap: conexión {NOMBRE} lista ({URI})")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        print(f"bootstrap: conexión {NOMBRE} falló: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

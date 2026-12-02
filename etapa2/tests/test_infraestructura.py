"""E2-11: metastore Hive (Thrift 9083) responde y persiste tras reinicio.

Lo habilita ``E2_INFRA=1`` (scripts/etapa2-test). En el gate del host se omite.
La sonda corre en un proceso aparte para no reutilizar un SparkContext parado.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.parse
from pathlib import Path

_INFRA = os.environ.get("E2_INFRA") == "1"
_METASTORE = os.environ.get("E2_METASTORE_HOST", "hive-metastore")
_BASE = "probe_e2_11"
_SERVICIOS = ("metastore-db", "hive-metastore")


def _sesion():
    from pyspark.sql import SparkSession

    return (
        SparkSession.builder.appName("e2-11")
        .master("local[1]")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.sql.warehouse.dir", "/tmp/e2-11-warehouse")
        .config("spark.hadoop.hive.metastore.uris", f"thrift://{_METASTORE}:9083")
        .config("hive.metastore.uris", f"thrift://{_METASTORE}:9083")
        .config("spark.hadoop.hive.metastore.client.socket.timeout", "20s")
        .enableHiveSupport()
        .getOrCreate()
    )


def _nombres(spark) -> list[str]:
    nombres = []
    for fila in spark.sql("SHOW DATABASES").collect():
        datos = fila.asDict()
        nombres.append(datos.get("namespace") or datos.get("databaseName") or next(iter(datos.values())))
    return nombres


def _cli(accion: str) -> None:
    # Derby embebido caería en el cwd; /tmp no es el repo montado.
    os.chdir("/tmp")
    spark = _sesion()
    try:
        if accion == "crear":
            spark.sql(
                f"CREATE DATABASE IF NOT EXISTS {_BASE} LOCATION '/tmp/{_BASE}'"
            )
        elif accion == "existe":
            nombres = _nombres(spark)
            if _BASE not in nombres:
                raise SystemExit(f"falta {_BASE}: {nombres}")
        else:
            raise SystemExit(f"acción desconocida: {accion}")
    finally:
        spark.stop()


class _Docker:
    """API de Docker por el socket (el contenedor spark no trae el CLI)."""

    def __init__(self) -> None:
        self._proyecto = self._proyecto_propio()

    def _req(self, method: str, path: str) -> bytes:
        import http.client

        class _Unix(http.client.HTTPConnection):
            def connect(self):  # noqa: ANN201
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.settimeout(30)
                s.connect("/var/run/docker.sock")
                self.sock = s

        conn = _Unix("localhost")
        try:
            conn.request(method, path)
            resp = conn.getresponse()
            body = resp.read()
            if resp.status >= 300:
                raise RuntimeError(f"docker {method} {path} -> {resp.status} {body[:300]!r}")
            return body
        finally:
            conn.close()

    def _proyecto_propio(self) -> str:
        info = json.loads(self._req("GET", f"/containers/{socket.gethostname()}/json"))
        return info["Config"]["Labels"]["com.docker.compose.project"]

    def _id(self, servicio: str) -> str:
        filtros = urllib.parse.quote(
            json.dumps(
                {
                    "label": [
                        f"com.docker.compose.project={self._proyecto}",
                        f"com.docker.compose.service={servicio}",
                        "com.docker.compose.oneoff=False",
                    ]
                }
            )
        )
        lista = json.loads(self._req("GET", f"/containers/json?all=1&filters={filtros}"))
        if not lista:
            raise RuntimeError(f"no está el servicio {servicio}")
        return lista[0]["Id"]

    def reiniciar(self, servicio: str) -> None:
        self._req("POST", f"/containers/{self._id(servicio)}/restart")

    def sano(self, servicio: str) -> bool:
        info = json.loads(self._req("GET", f"/containers/{self._id(servicio)}/json"))
        salud = (info.get("State") or {}).get("Health") or {}
        return salud.get("Status") == "healthy"


def _esperar(pred, segundos: int, mensaje: str) -> None:
    fin = time.time() + segundos
    ultimo = "sin intento"
    while time.time() < fin:
        try:
            if pred():
                return
            ultimo = "aún no"
        except OSError as exc:
            ultimo = str(exc)
        time.sleep(2)
    raise AssertionError(f"{mensaje}: {ultimo}")


def _thrift_abierto() -> bool:
    with socket.create_connection((_METASTORE, 9083), 3):
        return True


@unittest.skipUnless(_INFRA, "omitido: E2_INFRA no está (lo fija scripts/etapa2-test)")
class MetastoreE211(unittest.TestCase):
    """Req: E2-11 — catálogo en Postgres sobrevive al reinicio del metastore."""

    def test_E2_11_metastore_responde_y_persiste_tras_reinicio(self):
        self._probe("crear")
        docker = _Docker()
        for servicio in _SERVICIOS:
            docker.reiniciar(servicio)
        _esperar(lambda: docker.sano("metastore-db"), 90, "metastore-db no quedó sano")
        _esperar(lambda: docker.sano("hive-metastore"), 120, "hive-metastore no quedó sano")
        _esperar(_thrift_abierto, 30, "Thrift 9083 no volvió")
        self._probe("existe")

    def _probe(self, accion: str) -> None:
        script = str(Path(__file__).resolve())
        proc = subprocess.run(
            [sys.executable, script, accion],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            detalle = (proc.stderr or proc.stdout or "").strip()
            self.fail(f"sonda {accion} salió {proc.returncode}: {detalle[-2000:]}")


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] in ("crear", "existe"):
        _cli(sys.argv[1])
    else:
        unittest.main()

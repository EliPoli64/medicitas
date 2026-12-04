"""B-02: cierra y reabre la lectura externa (Thrift) durante la publicación.

``estado_publicacion`` ya barre los datasets de Superset. Quien consulta por
Thrift directo o por SQL Lab del admin no pasa por esos datasets: durante
``publicar`` + ``registrar`` el servicio ``spark-thrift`` se detiene y se
reanuda al terminar (también si la publicación falla).
"""
from __future__ import annotations

import json
import os
import socket
import sys
import time
import urllib.parse
from pathlib import Path

from jobs.comun import salida

UNIDAD = "lectura_externa"
_SERVICIO = "spark-thrift"
_SOCK = Path(os.environ.get("DOCKER_SOCK", "/var/run/docker.sock"))


class _Docker:
    """Cliente mínimo por el socket: el contenedor airflow no trae el CLI."""

    def __init__(self) -> None:
        if not _SOCK.exists():
            raise RuntimeError(f"no hay socket Docker en {_SOCK}")
        self._proyecto = self._proyecto_propio()

    def _req(self, method: str, path: str, body: bytes | None = None) -> bytes:
        import http.client

        class _Unix(http.client.HTTPConnection):
            def connect(self):  # noqa: ANN201
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.settimeout(30)
                s.connect(str(_SOCK))
                self.sock = s

        conn = _Unix("localhost")
        try:
            headers = {"Content-Type": "application/json"} if body is not None else {}
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            # 304: ya estaba detenido/arrancado; no es error para cerrar/abrir.
            if resp.status >= 300 and resp.status != 304:
                raise RuntimeError(f"docker {method} {path} -> {resp.status} {data[:300]!r}")
            return data
        finally:
            conn.close()

    def _proyecto_propio(self) -> str:
        info = json.loads(self._req("GET", f"/containers/{socket.gethostname()}/json"))
        return info["Config"]["Labels"]["com.docker.compose.project"]

    def _id(self) -> str:
        filtros = urllib.parse.quote(
            json.dumps(
                {
                    "label": [
                        f"com.docker.compose.project={self._proyecto}",
                        f"com.docker.compose.service={_SERVICIO}",
                        "com.docker.compose.oneoff=False",
                    ]
                }
            )
        )
        lista = json.loads(self._req("GET", f"/containers/json?all=1&filters={filtros}"))
        if not lista:
            raise RuntimeError(f"no está el servicio {_SERVICIO}")
        return lista[0]["Id"]

    def detener(self) -> None:
        self._req("POST", f"/containers/{self._id()}/stop")

    def arrancar(self) -> None:
        self._req("POST", f"/containers/{self._id()}/start")

    def sano(self) -> bool:
        info = json.loads(self._req("GET", f"/containers/{self._id()}/json"))
        salud = (info.get("State") or {}).get("Health") or {}
        estado = (info.get("State") or {}).get("Status")
        if salud:
            return salud.get("Status") == "healthy"
        return estado == "running"


def _pausar_habilitado() -> bool:
    return os.environ.get("ETL_PAUSAR_THRIFT", "1") != "0"


def cerrar() -> salida.Resultado:
    """Detiene spark-thrift para que nadie lea a mitad de publicación."""
    if not _pausar_habilitado() or not _SOCK.exists():
        # ok + detalle: Resultado.codigo no conoce "omitido" y lo trataría
        # como infra; el DAG no debe fallar por falta de socket en un
        # entorno sin él (la barrera de datasets sigue activa).
        return salida.Resultado(
            unidad=UNIDAD,
            detalle="omitido: sin socket Docker o ETL_PAUSAR_THRIFT=0",
        )
    docker = _Docker()
    docker.detener()
    return salida.Resultado(unidad=UNIDAD, detalle=f"{_SERVICIO} detenido")


def abrir() -> salida.Resultado:
    """Reanuda spark-thrift y espera a que vuelva a aceptar conexiones."""
    if not _pausar_habilitado() or not _SOCK.exists():
        return salida.Resultado(
            unidad=UNIDAD,
            detalle="omitido: sin socket Docker o ETL_PAUSAR_THRIFT=0",
        )
    docker = _Docker()
    docker.arrancar()
    fin = time.time() + 180
    while time.time() < fin:
        if docker.sano():
            return salida.Resultado(unidad=UNIDAD, detalle=f"{_SERVICIO} sano")
        time.sleep(3)
    return salida.error(UNIDAD, f"{_SERVICIO} no quedó sano a tiempo")


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in ("cerrar", "abrir"):
        salida.error(UNIDAD, "uso: lectura_externa cerrar|abrir").imprimir()
        salida.terminar(salida.EXIT_INFRA)
    accion = args[0]
    try:
        resultado = cerrar() if accion == "cerrar" else abrir()
    except Exception as exc:  # noqa: BLE001
        salida.error(UNIDAD, str(exc)).imprimir()
        salida.terminar(salida.EXIT_INFRA)
    resultado.imprimir()
    salida.terminar(resultado.codigo())


if __name__ == "__main__":
    etapa2 = Path(__file__).resolve().parents[2]
    if str(etapa2) not in sys.path:
        sys.path.insert(0, str(etapa2))
    main()

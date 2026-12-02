"""Módulo `sasl` sobre pure-sasl.

thrift_sasl / PyHive importan el paquete C `sasl` (libsasl2). Este archivo se
copia como `sasl.py` para no compilar. Solo PLAIN, que es lo que pide
`hive.server2.authentication=NONE`.
"""
from __future__ import annotations

from puresasl.client import SASLClient


class Client:
    def __init__(self) -> None:
        self._attrs: dict[str, str] = {}
        self._impl: SASLClient | None = None
        self._error = ""

    def setAttr(self, name: str, value) -> None:  # noqa: ANN001, N802
        if isinstance(value, bytes):
            value = value.decode()
        self._attrs[name] = "" if value is None else str(value)

    def init(self) -> None:  # noqa: A003
        return None

    def start(self, mechanism: str):
        try:
            self._impl = SASLClient(
                self._attrs.get("host") or "localhost",
                service=self._attrs.get("service") or "hive",
                mechanism=mechanism,
                username=self._attrs.get("username") or "",
                password=self._attrs.get("password") or "",
            )
            self._impl.choose_mechanism([mechanism])
            inicial = self._impl.process()
            if inicial is None:
                inicial = b""
            elif isinstance(inicial, str):
                inicial = inicial.encode()
            elegido = self._impl.mechanism or mechanism
            return True, elegido, inicial
        except Exception as exc:  # pragma: no cover - lo ve el handshake
            self._error = str(exc)
            return False, mechanism, b""

    def step(self, challenge):  # noqa: ANN001
        try:
            if self._impl is None:
                raise RuntimeError("SASL sin start")
            reto = challenge if challenge else None
            resp = self._impl.process(reto)
            if resp is None:
                resp = b""
            elif isinstance(resp, str):
                resp = resp.encode()
            return True, resp
        except Exception as exc:  # pragma: no cover
            self._error = str(exc)
            return False, b""

    def encode(self, data):  # noqa: ANN001
        # QOP auth: PLAIN no envuelve. thrift_sasl compara len(encoded)==len(data).
        if isinstance(data, str):
            data = data.encode()
        return True, data

    def decode(self, data):  # noqa: ANN001
        if isinstance(data, str):
            data = data.encode()
        return True, data

    def getError(self) -> str:  # noqa: N802
        return self._error

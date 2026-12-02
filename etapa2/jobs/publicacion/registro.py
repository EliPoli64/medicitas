"""Registro persistente de publicaciones (CR-7)."""
from __future__ import annotations

import contextlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from jobs.comun.volumenes import Rutas

PENDIENTE = "publicacion.pendiente.json"
GENERACION = "generacion.json"
LOTES = "lotes_aplicados.jsonl"
EVENTOS = "publicacion.jsonl"
CERROJO = "publicacion.lock"


class PublicacionEnCurso(RuntimeError):
    """Otra publicación está pendiente o activa."""


class EstadoPublicacionInvalido(RuntimeError):
    """El registro persistente no se puede leer sin ambigüedad."""


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _escribir_json(ruta: Path, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(f".{ruta.name}.tmp-{os.getpid()}")
    with temporal.open("w", encoding="utf-8", newline="\n") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2)
        archivo.write("\n")
        archivo.flush()
        os.fsync(archivo.fileno())
    os.replace(temporal, ruta)


def leer_json(ruta: Path, defecto: dict | None = None) -> dict | None:
    if not ruta.is_file():
        return defecto
    try:
        with ruta.open(encoding="utf-8") as archivo:
            return json.load(archivo)
    except (OSError, json.JSONDecodeError) as exc:
        raise EstadoPublicacionInvalido(f"{ruta}: {exc}") from exc


def leer_pendiente(rutas: Rutas) -> dict | None:
    return leer_json(rutas.estado / PENDIENTE)


def crear_pendiente(rutas: Rutas, datos: dict) -> bool:
    """Crea el aviso de bloqueo de forma exclusiva; False si ya existía."""
    ruta = rutas.estado / PENDIENTE
    ruta.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2)
        archivo.write("\n")
        archivo.flush()
        os.fsync(archivo.fileno())
    return True


def actualizar_pendiente(rutas: Rutas, datos: dict) -> None:
    _escribir_json(rutas.estado / PENDIENTE, datos)


def borrar_pendiente(rutas: Rutas) -> None:
    (rutas.estado / PENDIENTE).unlink(missing_ok=True)


def anotar(rutas: Rutas, evento: dict) -> None:
    """Añade un evento al diario; cada línea queda antes de seguir."""
    ruta = rutas.estado / EVENTOS
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a", encoding="utf-8", newline="\n") as archivo:
        archivo.write(
            json.dumps({"instante": ahora(), **evento}, ensure_ascii=False) + "\n"
        )
        archivo.flush()
        os.fsync(archivo.fileno())


def lotes_aplicados(rutas: Rutas) -> set[str]:
    ruta = rutas.estado / LOTES
    if not ruta.is_file():
        return set()
    lotes: set[str] = set()
    with ruta.open(encoding="utf-8") as archivo:
        for linea in archivo:
            if not linea.strip():
                continue
            try:
                lotes.add(json.loads(linea)["lote_id"])
            except (json.JSONDecodeError, KeyError, TypeError) as exc:
                raise EstadoPublicacionInvalido(f"{ruta}: línea ilegible") from exc
    return lotes


def registrar_lote(rutas: Rutas, datos: dict) -> bool:
    """Anota el lote una sola vez; repetir la publicación no duplica."""
    if datos["lote_id"] in lotes_aplicados(rutas):
        return False
    ruta = rutas.estado / LOTES
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a", encoding="utf-8", newline="\n") as archivo:
        archivo.write(json.dumps(datos, ensure_ascii=False) + "\n")
        archivo.flush()
        os.fsync(archivo.fileno())
    return True


def leer_generacion(rutas: Rutas) -> dict:
    datos = leer_json(rutas.estado / GENERACION, {})
    if not isinstance(datos, dict):
        raise EstadoPublicacionInvalido(f"{rutas.estado / GENERACION}: no es un objeto")
    return datos


def escribir_generacion(rutas: Rutas, datos: dict) -> None:
    _escribir_json(rutas.estado / GENERACION, datos)


@contextlib.contextmanager
def cerrojo(rutas: Rutas):
    """Exclusión entre publicaciones en el mismo volumen (Linux/Docker)."""
    ruta = rutas.estado / CERROJO
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a+") as archivo:
        try:
            import fcntl  # noqa: PLC0415 - solo existe en Linux/macOS
        except ImportError:
            yield
            return
        try:
            fcntl.flock(archivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise PublicacionEnCurso("otra publicación está en curso") from exc
        try:
            yield
        finally:
            try:
                fcntl.flock(archivo.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass

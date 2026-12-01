"""Punto de control de la extracción (E2-2, E2-3).

Es un archivo aparte del estado de aplicación del warehouse (E2-2: «la
aplicación al warehouse tiene su propio estado»). Se avanza **solo** después de
persistir y validar el lote, y nunca retrocede: un lote reejecutado desde un
cursor viejo se relee (el dedup del warehouse lo absorbe), pero el punto de
control no vuelve atrás y no se pierden cambios.

Formato:

    {"cursor": {"actualizadoEn": "...", "citaId": "..."},
     "loteId": "...", "actualizadoEn": "..."}

Escritura atómica: temporal + ``os.replace``. Un archivo a medias no existe.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .corte import Cursor


class PuntoControlInvalido(Exception):
    """El punto de control no se puede leer o el avance no es seguro."""


def leer(ruta: Path) -> dict | None:
    if not ruta.is_file():
        return None
    try:
        with ruta.open(encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except (OSError, json.JSONDecodeError) as exc:
        raise PuntoControlInvalido(f"{ruta}: ilegible ({exc})") from exc
    if not isinstance(datos, dict) or "cursor" not in datos:
        raise PuntoControlInvalido(f"{ruta}: sin cursor")
    return datos


def cursor(ruta: Path) -> Cursor | None:
    datos = leer(ruta)
    if datos is None:
        return None
    return Cursor.desde_json(datos["cursor"])


def escribir(ruta: Path, posicion: Cursor, lote_id: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    datos = {
        "cursor": posicion.a_json(),
        "loteId": lote_id,
        "actualizadoEn": datetime.now(timezone.utc).isoformat(),
    }
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    with temporal.open("w", encoding="utf-8", newline="\n") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2)
        archivo.write("\n")
        archivo.flush()
        os.fsync(archivo.fileno())
    os.replace(temporal, ruta)


def avanzar(ruta: Path, posicion: Cursor, lote_id: str) -> bool:
    """Avanza si el lote llegó más lejos; devuelve False si no hubo avance."""
    actual = cursor(ruta)
    if actual is not None and posicion <= actual:
        return False
    escribir(ruta, posicion, lote_id)
    return True

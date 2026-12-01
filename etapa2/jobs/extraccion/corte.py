"""Corte incremental por keyset (E0-2, E2-2).

La ventana se pide por ``(actualizadoEn, id)``, no por el máximo de
``actualizadoEn``: dos citas de la misma transacción (reprogramar la original y
crear la hija) comparten marca y, sin el desempate por id, una de las dos se
perdería o se leería dos veces.

Regla del corte:
  * el extremo superior lo da la base con el candado tomado (``candado.py``),
    nunca el reloj del contenedor;
  * el extremo inferior es el cursor del último lote **validado**;
  * ambos extremos son inclusivos en el inicio y exclusivos al final
    (``> desde AND <= hasta``), así un reintento relee como mucho una fila y
    nunca pierde.

PostgreSQL compara filas de forma lexicográfica, que es exactamente lo que
necesita el keyset: ``("actualizadoEn","id") > (t, id)``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Mapping


class CorteInvalido(Exception):
    """La ventana o el cursor no son utilizables."""


@dataclass(frozen=True, order=True)
class Cursor:
    """Posición del último registro leído: marca de tiempo + desempate."""

    actualizado_en: datetime
    cita_id: str

    def __post_init__(self) -> None:
        if self.actualizado_en.tzinfo is None:
            raise CorteInvalido("el cursor necesita zona horaria")
        if not self.cita_id:
            raise CorteInvalido("el cursor necesita cita_id")

    def a_json(self) -> dict:
        return {
            "actualizadoEn": self.actualizado_en.astimezone(timezone.utc).isoformat(),
            "citaId": self.cita_id,
        }

    @classmethod
    def desde_json(cls, datos: Mapping[str, str] | None) -> "Cursor | None":
        if not datos:
            return None
        try:
            marca = datetime.fromisoformat(datos["actualizadoEn"].replace("Z", "+00:00"))
            return cls(marca, datos["citaId"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CorteInvalido(f"cursor ilegible: {datos!r}") from exc


def _literal_tiempo(momento: datetime) -> str:
    return "'" + momento.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") + "'::timestamptz"


def _literal_uuid(cita_id: str) -> str:
    return "'" + str(uuid.UUID(cita_id)) + "'::uuid"


def validar_ventana(desde: Cursor | None, hasta: Cursor) -> None:
    if desde is not None and desde > hasta:
        raise CorteInvalido(f"ventana invertida: desde={desde.a_json()} hasta={hasta.a_json()}")


def predicado(desde: Cursor | None, hasta: Cursor) -> str:
    """Predicado SQL de la ventana, listo para embeber en la consulta JDBC."""
    validar_ventana(desde, hasta)
    partes = [
        f'("actualizadoEn","id") <= ({_literal_tiempo(hasta.actualizado_en)}, {_literal_uuid(hasta.cita_id)})'
    ]
    if desde is not None:
        partes.insert(
            0,
            f'("actualizadoEn","id") > ({_literal_tiempo(desde.actualizado_en)}, {_literal_uuid(desde.cita_id)})',
        )
    return " AND ".join(partes)


def _clave(fila: Mapping[str, object]) -> tuple[datetime, str]:
    marca = fila["actualizado_en"]
    if not isinstance(marca, datetime):
        raise CorteInvalido(f"fila sin actualizado_en utilizable: {fila!r}")
    if marca.tzinfo is None:
        marca = marca.replace(tzinfo=timezone.utc)
    return marca, str(fila["cita_id"])


def siguiente(filas: Iterable[Mapping[str, object]]) -> Cursor | None:
    """Cursor posterior a un lote: el máximo real de lo leído, no el pedido."""
    ultimo: Cursor | None = None
    for fila in filas:
        marca, cita_id = _clave(fila)
        candidato = Cursor(marca, cita_id)
        if ultimo is None or candidato > ultimo:
            ultimo = candidato
    return ultimo


def filas_de_ventana(
    filas: Iterable[Mapping[str, object]], desde: Cursor | None, hasta: Cursor
) -> list[Mapping[str, object]]:
    """Espejo en Python del predicado SQL; sirve para probar que no hay huecos."""
    ordinarias = sorted(filas, key=_clave)
    tope = _clave({"actualizado_en": hasta.actualizado_en, "cita_id": hasta.cita_id})
    piso = (
        _clave({"actualizado_en": desde.actualizado_en, "cita_id": desde.cita_id})
        if desde is not None
        else None
    )
    return [f for f in ordinarias if _clave(f) <= tope and (piso is None or _clave(f) > piso)]

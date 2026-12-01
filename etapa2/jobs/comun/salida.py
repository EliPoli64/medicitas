"""Línea de resultado de cada job (E0-4, E2-6).

Airflow no adivina: cada job imprime **una** línea JSON en stdout con los
contadores que la spec exige (leídas, válidas, rechazadas, aplicadas) y el
estado. Los logs de diagnóstico van a stderr.

Códigos de salida:
    0  el trabajo quedó aplicado y consistente
    2  rechazo de validación: no se aplicó nada
    3  error de infraestructura (Spark, base, volumen)

Un job nunca devuelve 0 con el trabajo a medias.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from typing import Any

EXIT_OK = 0
EXIT_VALIDACION = 2
EXIT_INFRA = 3


@dataclass(frozen=True)
class Resultado:
    """Contadores de una ejecución, tal como los consume Airflow."""

    unidad: str
    lote: str = ""
    leidas: int = 0
    validas: int = 0
    rechazadas: int = 0
    aplicadas: int = 0
    particiones: int = 0
    estado: str = "ok"
    detalle: str = ""

    def linea(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=False)

    def imprimir(self, archivo=None) -> None:
        print(self.linea(), file=archivo or sys.stdout, flush=True)

    def codigo(self) -> int:
        if self.estado == "ok":
            return EXIT_OK
        if self.estado == "validacion":
            return EXIT_VALIDACION
        return EXIT_INFRA


def error(unidad: str, detalle: str, *, lote: str = "", estado: str = "infra") -> Resultado:
    """Resultado de fallo con el detalle en una sola línea (sin trazas)."""
    return Resultado(unidad=unidad, lote=lote, estado=estado, detalle=detalle)


def imprimir(contadores: dict[str, Any]) -> None:
    """Compatibilidad: dict libre → una línea JSON (p. ej. indicadores)."""
    print(json.dumps(contadores, ensure_ascii=False), file=sys.stdout, flush=True)


def terminar(codigo: int) -> None:
    """Compatibilidad: sale con el código E0-4."""
    raise SystemExit(codigo)

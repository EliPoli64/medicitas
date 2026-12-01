"""Línea JSON de contadores y códigos de salida (E0-4)."""
from __future__ import annotations

import json
import sys
from typing import Any

EXIT_OK = 0
EXIT_VALIDACION = 2
EXIT_INFRA = 3


def imprimir(contadores: dict[str, Any]) -> None:
    """Escribe una sola línea JSON en stdout."""
    sys.stdout.write(json.dumps(contadores, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def terminar(codigo: int) -> None:
    raise SystemExit(codigo)
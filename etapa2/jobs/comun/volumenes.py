"""Rutas del pipeline en el volumen compartido (E0-5, E2-3).

Todo job lee rutas de aquí y nunca las escribe a mano: si el Compose monta el
volumen en otro sitio, se cambia la variable de entorno, no el código.

    ETL_RAW_DIR        zona cruda: lotes extraídos del OLTP (fuente de verdad)
    ETL_WAREHOUSE_DIR  warehouse: Parquet publicados + estado operativo
    ETL_ESTADO_DIR     estado operativo (por defecto <warehouse>/_estado)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

_RAW_POR_DEFECTO = "/data/raw"
_WAREHOUSE_POR_DEFECTO = "/data/warehouse"


@dataclass(frozen=True)
class Rutas:
    """Rutas absolutas del pipeline ya resueltas."""

    raw: Path
    warehouse: Path
    estado: Path

    @property
    def lotes(self) -> Path:
        return self.raw / "lotes"

    @property
    def punto_control(self) -> Path:
        return self.estado / "punto_control.json"

    @property
    def publicacion(self) -> Path:
        return self.estado / "publicacion.jsonl"

    def lote(self, lote_id: str) -> Path:
        return self.lotes / lote_id

    @classmethod
    def desde_entorno(cls, env: Mapping[str, str] | None = None) -> "Rutas":
        valores = os.environ if env is None else env
        raw = Path(valores.get("ETL_RAW_DIR", _RAW_POR_DEFECTO))
        warehouse = Path(valores.get("ETL_WAREHOUSE_DIR", _WAREHOUSE_POR_DEFECTO))
        estado = Path(valores.get("ETL_ESTADO_DIR", str(warehouse / "_estado")))
        return cls(raw=raw, warehouse=warehouse, estado=estado)

    def preparar(self) -> None:
        """Crea las carpetas que el extractor necesita (idempotente)."""
        for carpeta in (self.lotes, self.estado, self.warehouse):
            carpeta.mkdir(parents=True, exist_ok=True)

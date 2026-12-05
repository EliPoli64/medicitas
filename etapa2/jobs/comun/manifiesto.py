"""Lote crudo y manifiesto (E0-2, E2-3).

Un lote existe para el resto del pipeline cuando su manifiesto dice
``estado == "completo"`` y sus archivos coinciden con los hashes. El manifiesto
se escribe al final, sobre un temporal y con ``os.replace``: una extracción
interrumpida deja archivos sin manifiesto y nadie los lee.

Un lote incompleto no se borra ni se reutiliza: se queda para auditoría.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

MANIFIESTO = "_MANIFEST.json"
ESQUEMA_VERSION = 1
CAMPOS = (
    "loteId",
    "esquema",
    "corteDesde",
    "corteHasta",
    "filas",
    "sha256",
    "estado",
    "creadoEn",
)


class LoteIncompleto(Exception):
    """El lote no está listo: falta el manifiesto, está incompleto o no cuadra."""


def sha256_archivo(ruta: Path, bloque: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with ruta.open("rb") as archivo:
        for trozo in iter(lambda: archivo.read(bloque), b""):
            digest.update(trozo)
    return digest.hexdigest()


def escribir(carpeta: Path, datos: dict) -> Path:
    """Escribe el manifiesto de forma atómica; es el último paso del lote."""
    faltan = [campo for campo in CAMPOS if campo not in datos]
    if faltan:
        raise LoteIncompleto(f"manifiesto sin campos {faltan}")
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / MANIFIESTO
    temporal = carpeta / (MANIFIESTO + ".tmp")
    with temporal.open("w", encoding="utf-8", newline="\n") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2, sort_keys=False)
        archivo.write("\n")
        archivo.flush()
        os.fsync(archivo.fileno())
    os.replace(temporal, destino)
    return destino


def leer(carpeta: Path) -> dict:
    ruta = carpeta / MANIFIESTO
    if not ruta.is_file():
        raise LoteIncompleto(f"{carpeta}: sin {MANIFIESTO}")
    try:
        with ruta.open(encoding="utf-8") as archivo:
            return json.load(archivo)
    except (OSError, json.JSONDecodeError) as exc:
        raise LoteIncompleto(f"{carpeta}: manifiesto ilegible ({exc})") from exc


def verificar(carpeta: Path) -> dict:
    """Valida el lote completo: manifiesto, estado, archivos y hashes."""
    datos = leer(carpeta)
    faltan = [campo for campo in CAMPOS if campo not in datos]
    if faltan:
        raise LoteIncompleto(f"{carpeta}: manifiesto sin campos {faltan}")
    if datos["estado"] != "completo":
        raise LoteIncompleto(f"{carpeta}: estado {datos['estado']!r}")
    for nombre, esperado in datos["sha256"].items():
        archivo = carpeta / nombre
        if not archivo.is_file():
            raise LoteIncompleto(f"{carpeta}: falta {nombre}")
        if (obtenido := sha256_archivo(archivo)) != esperado:
            raise LoteIncompleto(f"{carpeta}: {nombre} alterado ({obtenido} != {esperado})")
    return datos


def lote_listo(carpeta: Path) -> bool:
    try:
        verificar(carpeta)
    except LoteIncompleto:
        return False
    return True


def listar_listos(lotes_dir: Path) -> list[Path]:
    """Lotes completos ordenados por nombre (el nombre lleva el corte)."""
    if not lotes_dir.is_dir():
        return []
    return sorted((p for p in lotes_dir.iterdir() if p.is_dir() and lote_listo(p)), key=lambda p: p.name)

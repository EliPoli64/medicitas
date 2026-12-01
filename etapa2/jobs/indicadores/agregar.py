"""Agregación de filas con desglose a nivel clínica/mes (conciliación E2-9)."""
from __future__ import annotations

ESTADOS = ("reservada", "atendida", "ausente", "cancelada", "reprogramada")


def agregar_conteo(filas: list[dict]) -> dict[str, int]:
    """Req: E2-9 — suma conteos (a) por profesional/servicio."""
    out = {e: 0 for e in ESTADOS}
    for f in filas:
        for e in ESTADOS:
            out[e] += int(f.get(e, 0) or 0)
    return out


def agregar_ausentismo(filas: list[dict]):
    """Req: E2-9 — ausentes/(atendidas+ausentes); NULL si denominador 0."""
    at = sum(int(f.get("atendidas", 0) or 0) for f in filas)
    au = sum(int(f.get("ausentes", 0) or 0) for f in filas)
    den = at + au
    return None if den == 0 else au / den


def agregar_cancelacion(filas: list[dict]):
    """Req: E2-9 — canceladas/(reservadas+atendidas+ausentes+canceladas)."""
    can = sum(int(f.get("canceladas", 0) or 0) for f in filas)
    den = sum(
        int(f.get(k, 0) or 0)
        for f in filas
        for k in ("reservadas", "atendidas", "ausentes", "canceladas")
    )
    return None if den == 0 else can / den


def agregar_anticipacion(filas: list[dict]):
    """Req: E2-9 — promedio horas sin reprogramadas."""
    horas = sum(float(f.get("sum_horas", 0) or 0) for f in filas)
    n = sum(int(f.get("n_citas", 0) or 0) for f in filas)
    return None if n == 0 else horas / n


def filas_a_dicts(coleccion) -> list[dict]:
    return [r.asDict(recursive=True) for r in coleccion.collect()]
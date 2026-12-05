"""Carga y ejecución de las cuatro consultas Spark SQL de indicadores."""
from __future__ import annotations

import re
from pathlib import Path

_CONSULTAS = Path(__file__).resolve().parent / "consultas"
_TABLAS = (
    "hecho_cita",
    "dim_clinica",
    "dim_fecha",
    "dim_profesional",
    "dim_servicio",
    "ultima_carga",
)


def _calificar(sql: str, base: str) -> str:
    """Califica las tablas E0-3 con la base pedida (``analitica`` en el warehouse).

    Las pruebas locales usan vistas temporales y pasan ``base=""``; el CLI con
    ``--warehouse`` pasa ``analitica``. Nunca se resuelve por accidente contra la
    base ``default`` de la sesión (falso positivo B-01).
    """
    if not base:
        return sql
    for tabla in _TABLAS:
        sql = re.sub(
            rf"\b(FROM|JOIN)\s+{tabla}\b",
            rf"\1 {base}.{tabla}",
            sql,
        )
    return sql


def _sustituir(sql: str, clinica: str, mes: str) -> str:
    anio, mes_num = mes.split("-", 1)
    sql = sql.replace("${clinica_identificador}", clinica)
    sql = sql.replace("${anio}", anio)
    sql = sql.replace("${mes}", str(int(mes_num)))
    return sql


def _quitar_comentarios(sql: str) -> str:
    """De la cabecera de fórmula deja solo el SQL ejecutable."""
    lineas = []
    for linea in sql.splitlines():
        if linea.strip().startswith("--"):
            continue
        lineas.append(linea)
    cuerpo = "\n".join(lineas).strip()
    # Spark puede recibir un único statement
    partes = [p.strip() for p in re.split(r";\s*\n", cuerpo) if p.strip()]
    return partes[-1] if partes else cuerpo


def cargar(letra: str) -> str:
    """Req: E2-9 — lee a.sql … d.sql."""
    return (_CONSULTAS / f"{letra}.sql").read_text(encoding="utf-8")


def ejecutar(spark, letra: str, clinica: str, mes: str, base: str = ""):
    """Req: E2-9 — ejecuta una consulta con parámetros de clínica y mes.

    ``base`` califica las tablas (``analitica`` contra el warehouse); vacío deja
    las vistas temporales del control para las pruebas.
    """
    sql = _quitar_comentarios(_sustituir(_calificar(cargar(letra), base), clinica, mes))
    return spark.sql(sql)
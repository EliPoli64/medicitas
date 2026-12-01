"""Carga y ejecución de las cuatro consultas Spark SQL de indicadores."""
from __future__ import annotations

import re
from pathlib import Path

_CONSULTAS = Path(__file__).resolve().parent / "consultas"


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


def ejecutar(spark, letra: str, clinica: str, mes: str):
    """Req: E2-9 — ejecuta una consulta con parámetros de clínica y mes."""
    sql = _quitar_comentarios(_sustituir(cargar(letra), clinica, mes))
    return spark.sql(sql)
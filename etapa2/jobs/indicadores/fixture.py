"""Tablas de estrella E0-3 a partir del conjunto de control (lote 0 vía oráculo)."""
from __future__ import annotations

import hashlib
import importlib.util
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pyspark.sql import Row, SparkSession
from pyspark.sql.types import (
    BooleanType,
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

_CR = ZoneInfo("America/Costa_Rica")
_ETAPA2 = Path(__file__).resolve().parents[2]
_CONTROL = _ETAPA2 / "control"

_CLINICAS = {
    "clinica-norte": "Clínica Norte",
    "clinica-sur": "Clínica Sur",
    "clinica-este": "Clínica Este",
}

_SERVICIOS = {
    "s1": ("Consulta general", 30, "medicina-general"),
    "s2": ("Consulta especializada", 45, "medicina-general"),
}

_ESTADOS = ("reservada", "atendida", "ausente", "cancelada", "reprogramada")


def _importar_oraculo():
    ruta = _ETAPA2 / "tests" / "oraculo.py"
    spec = importlib.util.spec_from_file_location("oraculo", ruta)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def clave_surrogada(clinica_id: str, entidad_id: str) -> str:
    """Req: E2-9 — SK determinista E0-3."""
    digest = hashlib.sha256(f"{clinica_id}|{entidad_id}".encode()).hexdigest()
    return digest[:16]


def _instante(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def fecha_sk(iso: str) -> int:
    """Clave de dim_fecha: YYYYMMDD en zona CR."""
    t = _instante(iso).astimezone(_CR)
    return t.year * 10000 + t.month * 100 + t.day


def mes_particion(iso: str) -> tuple[int, int]:
    t = _instante(iso).astimezone(_CR)
    return t.year, t.month


def horas_anticipacion(creado_en: str, inicio: str) -> float:
    delta = _instante(inicio) - _instante(creado_en)
    return delta.total_seconds() / 3600.0


def filas_hecho(oraculo) -> list[dict]:
    """Req: E2-9 — hechos válidos post-dedup del control."""
    resultado = oraculo.procesar()
    filas = []
    for cita_id, h in resultado["hechos"].items():
        clinica_id = h["clinica_id"]
        anio, mes = mes_particion(h["inicio"])
        csk = clave_surrogada(clinica_id, clinica_id)
        psk = clave_surrogada(clinica_id, h["profesional_id"])
        ssk = clave_surrogada(clinica_id, h["servicio_id"])
        fcre = fecha_sk(h["creado_en"])
        fatn = fecha_sk(h["inicio"])
        dur = _SERVICIOS.get(h["servicio_id"], ("", 30, ""))[1]
        filas.append(
            {
                "cita_sk": clave_surrogada(clinica_id, cita_id),
                "cita_id": cita_id,
                "clinica_id": clinica_id,
                "clinica_sk": csk,
                "profesional_sk": psk,
                "servicio_sk": ssk,
                "fecha_creacion_sk": fcre,
                "fecha_atencion_sk": fatn,
                "cita_origen_id": h.get("cita_origen_id") or None,
                "estado": h["estado"],
                "version_aplicada": int(h["version"]),
                "creado_en": _instante(h["creado_en"]),
                "inicio": _instante(h["inicio"]),
                "fin": None,
                "duracion_minutos": dur,
                "horas_anticipacion": horas_anticipacion(h["creado_en"], h["inicio"]),
                "anio": anio,
                "mes": mes,
            }
        )
    return filas


def filas_dim_fecha(hechos: list[dict]) -> list[dict]:
    """Req: E2-9 — calendario mínimo que cubre creación y atención."""
    claves: set[int] = set()
    for h in hechos:
        claves.add(h["fecha_creacion_sk"])
        claves.add(h["fecha_atencion_sk"])
    filas = []
    for sk in sorted(claves):
        y = sk // 10000
        m = (sk // 100) % 100
        d = sk % 100
        fecha = datetime(y, m, d, tzinfo=_CR)
        trimestre = (m - 1) // 3 + 1
        dia = fecha.isoweekday()
        filas.append(
            {
                "fecha_sk": sk,
                "fecha": fecha.replace(hour=0, minute=0, second=0, microsecond=0),
                "anio": y,
                "mes": m,
                "trimestre": trimestre,
                "dia_semana": dia,
                "es_fin_semana": dia >= 6,
            }
        )
    return filas


def filas_dim_clinica(hechos_crudos: list[dict]) -> list[dict]:
    vistos: set[str] = set()
    filas = []
    for h in hechos_crudos:
        cid = h["clinica_id"]
        if cid in vistos:
            continue
        vistos.add(cid)
        filas.append(
            {
                "clinica_sk": clave_surrogada(cid, cid),
                "clinica_id": cid,
                "identificador": cid,
                "nombre": _CLINICAS.get(cid, cid),
            }
        )
    return filas


def filas_dim_servicio(hechos_crudos: list[dict]) -> list[dict]:
    vistos: set[tuple[str, str]] = set()
    filas = []
    for h in hechos_crudos:
        clave = (h["clinica_id"], h["servicio_id"])
        if clave in vistos:
            continue
        vistos.add(clave)
        nombre, dur, esp = _SERVICIOS.get(h["servicio_id"], (h["servicio_id"], 30, ""))
        filas.append(
            {
                "servicio_sk": clave_surrogada(h["clinica_id"], h["servicio_id"]),
                "servicio_id": h["servicio_id"],
                "clinica_id": h["clinica_id"],
                "nombre": nombre,
                "duracion_minutos": dur,
                "especialidad": esp,
            }
        )
    return filas


def filas_dim_profesional(oraculo) -> list[dict]:
    """Una fila por (clinica, profesional) para el join de indicadores.

    El lote 2 repite el cambio de p2; si se insertan dos filas con el mismo
    profesional_sk, el JOIN multiplica hechos (E2-9).
    """
    profs = oraculo.leer("profesionales_lote2.csv")
    filas = []
    vistos: set[tuple[str, str]] = set()
    for p in profs:
        cid = p["clinica_id"]
        clave = (cid, p["profesional_id"])
        if clave in vistos:
            continue
        vistos.add(clave)
        filas.append(
            {
                "profesional_sk": clave_surrogada(cid, p["profesional_id"]),
                "profesional_id": p["profesional_id"],
                "clinica_id": cid,
                "especialidad": p["especialidad"],
                "vigente_desde": _instante(p["actualizado_en"]),
                "vigente_hasta": None,
                "es_actual": True,
            }
        )
    return filas


def _esquema_dim_fecha() -> StructType:
    return StructType(
        [
            StructField("fecha_sk", IntegerType()),
            StructField("fecha", TimestampType()),
            StructField("anio", IntegerType()),
            StructField("mes", IntegerType()),
            StructField("trimestre", IntegerType()),
            StructField("dia_semana", IntegerType()),
            StructField("es_fin_semana", BooleanType()),
        ]
    )


def _esquema_dim_clinica() -> StructType:
    return StructType(
        [
            StructField("clinica_sk", StringType()),
            StructField("clinica_id", StringType()),
            StructField("identificador", StringType()),
            StructField("nombre", StringType()),
        ]
    )


def _esquema_dim_servicio() -> StructType:
    return StructType(
        [
            StructField("servicio_sk", StringType()),
            StructField("servicio_id", StringType()),
            StructField("clinica_id", StringType()),
            StructField("nombre", StringType()),
            StructField("duracion_minutos", IntegerType()),
            StructField("especialidad", StringType()),
        ]
    )


def _esquema_dim_profesional() -> StructType:
    return StructType(
        [
            StructField("profesional_sk", StringType()),
            StructField("profesional_id", StringType()),
            StructField("clinica_id", StringType()),
            StructField("especialidad", StringType()),
            StructField("vigente_desde", TimestampType()),
            StructField("vigente_hasta", TimestampType()),
            StructField("es_actual", BooleanType()),
        ]
    )


def _esquema_hecho() -> StructType:
    return StructType(
        [
            StructField("cita_sk", StringType()),
            StructField("cita_id", StringType()),
            StructField("clinica_id", StringType()),
            StructField("clinica_sk", StringType()),
            StructField("profesional_sk", StringType()),
            StructField("servicio_sk", StringType()),
            StructField("fecha_creacion_sk", IntegerType()),
            StructField("fecha_atencion_sk", IntegerType()),
            StructField("cita_origen_id", StringType()),
            StructField("estado", StringType()),
            StructField("version_aplicada", LongType()),
            StructField("creado_en", TimestampType()),
            StructField("inicio", TimestampType()),
            StructField("fin", TimestampType()),
            StructField("duracion_minutos", IntegerType()),
            StructField("horas_anticipacion", DoubleType()),
            StructField("anio", IntegerType()),
            StructField("mes", IntegerType()),
        ]
    )


def publicar_control(spark: SparkSession) -> None:
    """Req: E2-9 — vistas E0-3 desde el oráculo sobre el control (lote 0)."""
    o = _importar_oraculo()
    crudos = list(o.procesar()["hechos"].values())
    hechos = filas_hecho(o)
    tablas = {
        "hecho_cita": (hechos, _esquema_hecho()),
        "dim_fecha": (filas_dim_fecha(hechos), _esquema_dim_fecha()),
        "dim_clinica": (filas_dim_clinica(crudos), _esquema_dim_clinica()),
        "dim_servicio": (filas_dim_servicio(crudos), _esquema_dim_servicio()),
        "dim_profesional": (filas_dim_profesional(o), _esquema_dim_profesional()),
    }
    for nombre, (filas, esquema) in tablas.items():
        if not filas:
            continue
        if esquema:
            df = spark.createDataFrame([Row(**f) for f in filas], schema=esquema)
        else:
            df = spark.createDataFrame([Row(**f) for f in filas])
        df.createOrReplaceTempView(nombre)


def asegurar_oraculo_en_path() -> None:
    tests = str(_ETAPA2 / "tests")
    if tests not in sys.path:
        sys.path.insert(0, tests)
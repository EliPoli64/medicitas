"""Modelo de referencia, en Python puro, de las reglas de la spec sobre el control.

No es el pipeline (ese es PySpark): sirve para comprobar que `esperado.json`,
escrito a mano, es coherente con los datos y las fórmulas del enunciado.
"""
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

CONTROL = Path(__file__).resolve().parent.parent / "control"
ESTADOS = ("reservada", "atendida", "ausente", "cancelada", "reprogramada")
# shortcut: Costa Rica no tiene horario de verano, offset fijo; cambiar a zoneinfo si el dominio sale de CR.
CR = timezone(timedelta(hours=-6))


def leer(nombre):
    with open(CONTROL / nombre, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def esperado():
    with open(CONTROL / "esperado.json", encoding="utf-8") as f:
        return json.load(f)


def fecha(texto):
    return datetime.fromisoformat(texto)


def mes(texto):
    return fecha(texto).astimezone(CR).strftime("%Y-%m")


def validar(fila, profesionales):
    if not fila["clinica_id"]:
        return "clinica_vacia"
    if fila["estado"] not in ESTADOS:
        return "estado_invalido"
    if not fila["inicio"]:
        return "inicio_nulo"
    if fila["profesional_id"] not in profesionales:
        return "profesional_inexistente"
    return None


def procesar():
    """Aplica los lotes en orden: valida, descarta duplicados y versiones atrasadas."""
    profesionales = {f["profesional_id"] for f in leer("profesionales_lote1.csv")}
    r = {"leidas": 0, "rechazos": {}, "duplicados": 0, "obsoletas": 0, "hechos": {}}
    vistos = set()
    for lote in ("citas_lote1.csv", "citas_lote2.csv"):
        for fila in leer(lote):
            r["leidas"] += 1
            motivo = validar(fila, profesionales)
            if motivo:
                r["rechazos"][fila["cita_id"]] = motivo
                continue
            version = int(fila["version"])
            clave = (fila["cita_id"], version)
            if clave in vistos:
                r["duplicados"] += 1
                continue
            vistos.add(clave)
            actual = r["hechos"].get(fila["cita_id"])
            if actual and version < int(actual["version"]):
                r["obsoletas"] += 1
                continue
            r["hechos"][fila["cita_id"]] = fila
    return r


def razon(num, den):
    return None if den == 0 else num / den


def indicadores(hechos):
    """Cuatro indicadores de E2-9 por (clínica, mes de la atención programada)."""
    grupos = {}
    for h in hechos.values():
        grupos.setdefault((h["clinica_id"], mes(h["inicio"])), []).append(h)
    clinicas = {h["clinica_id"] for h in hechos.values()}
    meses = {mes(h["inicio"]) for h in hechos.values()}
    salida = {}
    for c in sorted(clinicas):
        for m in sorted(meses):
            filas = grupos.get((c, m), [])
            n = {e: sum(1 for f in filas if f["estado"] == e) for e in ESTADOS}
            horas = [(fecha(f["inicio"]) - fecha(f["creado_en"])).total_seconds() / 3600
                     for f in filas if f["estado"] != "reprogramada"]
            salida[(c, m)] = {
                "conteo": n,
                "ausentismo": razon(n["ausente"], n["atendida"] + n["ausente"]),
                "cancelacion": razon(n["cancelada"], n["reservada"] + n["atendida"] + n["ausente"] + n["cancelada"]),
                "anticipacion_horas": razon(sum(horas), len(horas)),
            }
    return salida


def versiones_profesional():
    """SCD2: una versión por cambio de especialidad, detectado comparando lotes."""
    versiones = {}
    for lote in ("profesionales_lote1.csv", "profesionales_lote2.csv"):
        for f in leer(lote):
            lista = versiones.setdefault(f["profesional_id"], [])
            if not lista or lista[-1]["especialidad"] != f["especialidad"]:
                if lista:
                    lista[-1]["hasta"] = f["actualizado_en"]
                lista.append({"especialidad": f["especialidad"], "desde": f["actualizado_en"], "hasta": None})
    for lista in versiones.values():
        for v in lista:
            v["actual"] = v["hasta"] is None
    return versiones


def especialidad_de(profesional, instante, versiones):
    t = fecha(instante)
    for v in versiones[profesional]:
        if fecha(v["desde"]) <= t and (v["hasta"] is None or t < fecha(v["hasta"])):
            return v["especialidad"]
    return None

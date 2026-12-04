"""Extractor por lotes del OLTP (E2-1, E2-2, E2-3).

Un lote = una foto consistente de la ventana incremental + las dimensiones
completas, con manifiesto escrito al final. El punto de control avanza solo
cuando el lote está verificado en disco.

Uso (desde ``etapa2/`` o con ``PYTHONPATH=etapa2``)::

    ETL_DB_DSN=postgres://medicitas_etl:...@db:5432/medicitas \
    python -m jobs.extraccion.extraer [--lote <id|auto>] [--desde <iso>] [--hasta <iso>]

``--desde`` y ``--hasta`` sirven para reprocesar una ventana a mano; sin ellos se
usa el punto de control y el reloj de la base. ``--lote auto`` (o omitirlo) usa el
identificador determinista del corte. El extremo superior efectivo nunca pasa del
reloj tomado con el candado.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from ..comun import esquema, manifiesto, salida
from ..comun import spark as spark_comun
from ..comun.volumenes import Rutas
from . import candado, corte, lote, punto

UNIDAD = "extraccion"

#: Id por encima de cualquier uuid real: el corte superior es "todo lo que haya
#: hasta esta marca", sin necesitar el id de la última fila.
UUID_TOPE = "ffffffff-ffff-ffff-ffff-ffffffffffff"

#: Id por debajo de cualquier uuid real: usado por ``--desde <iso>``.
UUID_PISO = "00000000-0000-0000-0000-000000000000"

_NOMBRE_LOTE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def hasta_por_candado(marca: datetime) -> corte.Cursor:
    return corte.Cursor(marca, UUID_TOPE)


def _desde_iso(texto: str) -> corte.Cursor:
    marca = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if marca.tzinfo is None:
        raise corte.CorteInvalido("--desde necesita zona horaria (p. ej. 2026-11-01T00:00:00Z)")
    return corte.Cursor(marca, UUID_PISO)


def _hasta_iso(texto: str) -> corte.Cursor:
    marca = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if marca.tzinfo is None:
        raise corte.CorteInvalido("--hasta necesita zona horaria (p. ej. 2026-11-30T00:00:00Z)")
    return hasta_por_candado(marca)


def _nombre_lote(valor: str | None) -> str | None:
    """Normaliza ``--lote``: None/auto deja que el corte elija el id."""
    if valor is None:
        return None
    limpio = valor.strip()
    if not limpio or limpio.lower() == "auto":
        return None
    if not _NOMBRE_LOTE.fullmatch(limpio):
        raise corte.CorteInvalido(
            f"--lote inválido: {valor!r} (usa letras, números, '.', '_' o '-')"
        )
    return limpio


def hasta_efectivo(
    manual: corte.Cursor | None, reloj_base: corte.Cursor
) -> tuple[corte.Cursor, bool]:
    """Acota ``--hasta`` al reloj de la base; devuelve (hasta, fue_acotado)."""
    if manual is None:
        return reloj_base, False
    if manual > reloj_base:
        return reloj_base, True
    return manual, False


def _ultimo_cursor(df) -> corte.Cursor | None:
    """Cursor real del lote: la fila más avanzada que se acaba de escribir."""
    from pyspark.sql import functions as F  # noqa: PLC0415 - dependencia opcional del job

    filas = df.orderBy(F.col("actualizado_en").desc(), F.col("cita_id").desc()).limit(1).collect()
    if not filas:
        return None
    marca = filas[0]["actualizado_en"]
    if marca.tzinfo is None:  # Spark devuelve el timestamp sin zona; el dato es UTC
        marca = marca.replace(tzinfo=timezone.utc)
    return corte.Cursor(marca, filas[0]["cita_id"])


def _lote_completo(rutas: Rutas, nombre_lote: str) -> dict | None:
    """Manifiesto de un lote ya terminado, o None si no existe/está incompleto."""
    carpeta = rutas.lote(nombre_lote)
    if not carpeta.is_dir():
        return None
    try:
        return manifiesto.verificar(carpeta)
    except manifiesto.LoteIncompleto:
        return None


def _aplicados(rutas: Rutas) -> set[str]:
    """Lotes ya publicados, leídos del diario de CR-7 sin importar su módulo."""
    ruta = rutas.estado / "lotes_aplicados.jsonl"
    if not ruta.is_file():
        return set()
    aplicados: set[str] = set()
    with ruta.open(encoding="utf-8") as archivo:
        for linea in archivo:
            if not linea.strip():
                continue
            try:
                aplicados.add(json.loads(linea)["lote_id"])
            except (json.JSONDecodeError, KeyError, TypeError):
                continue
    return aplicados


def _lote_pendiente(rutas: Rutas) -> tuple[Path, dict] | None:
    """Primer lote completo no publicado que no esté detrás del punto de control.

    Un lote huérfano (la corrida murió antes de publicarlo) tiene el mismo
    `corteHasta` que el punto de control. Los lotes de pruebas o de una carga
    anterior quedan por debajo y se ignoran para no reprocesar historia vieja.
    """
    aplicados = _aplicados(rutas)
    actual = punto.cursor(rutas.punto_control)
    for carpeta in manifiesto.listar_listos(rutas.lotes):
        if carpeta.name in aplicados:
            continue
        try:
            datos = manifiesto.verificar(carpeta)
            if actual is not None:
                hasta = corte.Cursor.desde_json(datos.get("corteHasta"))
                if hasta is None or hasta < actual:
                    continue
            return carpeta, datos
        except (manifiesto.LoteIncompleto, corte.CorteInvalido):
            continue
    return None


def extraer(
    rutas: Rutas,
    dsn: str,
    desde: corte.Cursor | None = None,
    hasta: corte.Cursor | None = None,
    nombre_lote: str | None = None,
    sesion=None,
    rehacer: bool = False,
    aplicar_pendientes: bool = True,
) -> salida.Resultado:
    """Lee la ventana, escribe el lote y avanza el punto de control.

    ``--lote X`` sobre un lote completo no vuelve a extraer ni lo borra: el DAG
    lo reutiliza para reprocesar (I-01). ``rehacer`` fuerza la relectura.
    """
    nombre_lote = _nombre_lote(nombre_lote)
    if nombre_lote and not rehacer:
        datos = _lote_completo(rutas, nombre_lote)
        if datos is not None:
            return salida.Resultado(
                unidad=UNIDAD,
                lote=nombre_lote,
                leidas=int(datos["filas"].get("citas", 0)),
                validas=int(datos["filas"].get("citas", 0)),
                detalle="lote completo existente; no se vuelve a extraer",
            )
    if nombre_lote is None and not rehacer and aplicar_pendientes:
        pendiente = _lote_pendiente(rutas)
        if pendiente is not None:
            carpeta, datos = pendiente
            return salida.Resultado(
                unidad=UNIDAD,
                lote=carpeta.name,
                leidas=int(datos["filas"].get("citas", 0)),
                validas=int(datos["filas"].get("citas", 0)),
                detalle="lote completo pendiente de aplicar; no se extrae otro",
            )

    spark = spark_comun.sesion() if sesion is None else sesion
    conexion = candado.conexion_jdbc(spark, dsn)
    lote_id = ""
    try:
        with candado.CandadoCitas(conexion) as lectura:
            hasta, acotado = hasta_efectivo(hasta, hasta_por_candado(lectura.hasta))
            corte.validar_ventana(desde, hasta)

            citas = spark_comun.leer_jdbc(
                spark, dsn, esquema.CITAS.select_ventana(corte.predicado(desde, hasta)), "citas"
            )
            tablas = {"citas": citas}
            for fuente in (esquema.PROFESIONALES, esquema.CLINICAS, esquema.SERVICIOS):
                tablas[fuente.nombre] = spark_comun.leer_jdbc(spark, dsn, fuente.select(), fuente.nombre)

            lote_id = nombre_lote or lote.id_lote(hasta)
            datos = lote.escribir_lote(
                rutas, lote_id, desde, hasta, tablas, reemplazar=rehacer
            )
            # Se valida lo escrito antes de mover el punto de control (E2-3).
            manifiesto.verificar(rutas.lote(lote_id))

            ultimo = _ultimo_cursor(citas) or hasta
            punto.avanzar(rutas.punto_control, ultimo, lote_id)

            leidas = int(datos["filas"]["citas"])
        detalle = "hasta acotado al reloj de la base" if acotado else ""
    finally:
        conexion.cerrar()

    return salida.Resultado(
        unidad=UNIDAD, lote=lote_id, leidas=leidas, validas=leidas, detalle=detalle
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobs.extraccion.extraer", description=__doc__)
    parser.add_argument("--lote", default=None, help="nombre del lote o 'auto' (por defecto, el del corte)")
    parser.add_argument("--desde", default=None, help="corte inferior ISO 8601; por defecto, el punto de control")
    parser.add_argument("--hasta", default=None, help="corte superior ISO 8601; por defecto, el reloj de la base")
    parser.add_argument("--dsn", default=os.environ.get("ETL_DB_DSN", ""), help="DSN del OLTP")
    parser.add_argument(
        "--rehacer",
        action="store_true",
        help="vuelve a extraer aunque el lote ya exista completo",
    )
    args = parser.parse_args(argv)

    rutas = Rutas.desde_entorno()

    try:
        rutas.preparar()
        if not args.dsn:
            resultado = salida.error(UNIDAD, "falta ETL_DB_DSN o --dsn")
            resultado.imprimir()
            return resultado.codigo()
        desde = _desde_iso(args.desde) if args.desde else punto.cursor(rutas.punto_control)
        hasta = _hasta_iso(args.hasta) if args.hasta else None
        resultado = extraer(
            rutas,
            args.dsn,
            desde=desde,
            hasta=hasta,
            nombre_lote=args.lote,
            rehacer=args.rehacer,
            aplicar_pendientes=args.desde is None and args.hasta is None,
        )
    except (corte.CorteInvalido, ValueError) as exc:
        resultado = salida.error(UNIDAD, f"{type(exc).__name__}: {exc}", estado="validacion")
    except Exception as exc:  # noqa: BLE001 - el código de salida es el contrato
        print(f"{UNIDAD}: {type(exc).__name__}: {exc}", file=sys.stderr)
        resultado = salida.error(UNIDAD, f"{type(exc).__name__}: {exc}")

    resultado.imprimir()
    return resultado.codigo()


if __name__ == "__main__":
    raise SystemExit(main())

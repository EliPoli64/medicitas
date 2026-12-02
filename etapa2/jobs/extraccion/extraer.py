"""Extractor por lotes del OLTP (E2-1, E2-2, E2-3).

Un lote = una foto consistente de la ventana incremental + las dimensiones
completas, con manifiesto escrito al final. El punto de control avanza solo
cuando el lote está verificado en disco.

Uso (desde ``etapa2/`` o con ``PYTHONPATH=etapa2``)::

    ETL_DB_DSN=postgres://medicitas_etl:...@db:5432/medicitas \
    python -m jobs.extraccion.extraer [--lote <id>] [--desde <iso>]

``--desde`` sirve para reprocesar una ventana a mano; sin él se usa el punto de
control. El extremo superior lo pone la base con el candado tomado.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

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


def hasta_por_candado(marca: datetime) -> corte.Cursor:
    return corte.Cursor(marca, UUID_TOPE)


def _desde_iso(texto: str) -> corte.Cursor:
    marca = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if marca.tzinfo is None:
        raise corte.CorteInvalido("--desde necesita zona horaria (p. ej. 2026-11-01T00:00:00Z)")
    return corte.Cursor(marca, UUID_PISO)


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


def extraer(
    rutas: Rutas,
    dsn: str,
    desde: corte.Cursor | None = None,
    nombre_lote: str | None = None,
    sesion=None,
) -> salida.Resultado:
    """Lee la ventana, escribe el lote y avanza el punto de control."""
    spark = spark_comun.sesion() if sesion is None else sesion
    conexion = candado.conexion_jdbc(spark, dsn)
    lote_id = ""
    try:
        with candado.CandadoCitas(conexion) as lectura:
            hasta = hasta_por_candado(lectura.hasta)
            corte.validar_ventana(desde, hasta)

            citas = spark_comun.leer_jdbc(
                spark, dsn, esquema.CITAS.select_ventana(corte.predicado(desde, hasta)), "citas"
            )
            tablas = {"citas": citas}
            for fuente in (esquema.PROFESIONALES, esquema.CLINICAS, esquema.SERVICIOS):
                tablas[fuente.nombre] = spark_comun.leer_jdbc(spark, dsn, fuente.select(), fuente.nombre)

            lote_id = nombre_lote or lote.id_lote(hasta)
            datos = lote.escribir_lote(rutas, lote_id, desde, hasta, tablas)
            # Se valida lo escrito antes de mover el punto de control (E2-3).
            manifiesto.verificar(rutas.lote(lote_id))

            ultimo = _ultimo_cursor(citas) or hasta
            punto.avanzar(rutas.punto_control, ultimo, lote_id)

            leidas = int(datos["filas"]["citas"])
    finally:
        conexion.cerrar()

    return salida.Resultado(unidad=UNIDAD, lote=lote_id, leidas=leidas, validas=leidas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobs.extraccion.extraer", description=__doc__)
    parser.add_argument("--lote", default=None, help="nombre del lote (por defecto, el del corte)")
    parser.add_argument("--desde", default=None, help="corte inferior ISO 8601; por defecto, el punto de control")
    parser.add_argument("--dsn", default=os.environ.get("ETL_DB_DSN", ""), help="DSN del OLTP")
    args = parser.parse_args(argv)

    rutas = Rutas.desde_entorno()

    try:
        rutas.preparar()
        if not args.dsn:
            resultado = salida.error(UNIDAD, "falta ETL_DB_DSN o --dsn")
            resultado.imprimir()
            return resultado.codigo()
        desde = _desde_iso(args.desde) if args.desde else punto.cursor(rutas.punto_control)
        resultado = extraer(rutas, args.dsn, desde=desde, nombre_lote=args.lote)
    except Exception as exc:  # noqa: BLE001 - el código de salida es el contrato
        print(f"{UNIDAD}: {type(exc).__name__}: {exc}", file=sys.stderr)
        resultado = salida.error(UNIDAD, f"{type(exc).__name__}: {exc}")

    resultado.imprimir()
    return resultado.codigo()


if __name__ == "__main__":
    raise SystemExit(main())

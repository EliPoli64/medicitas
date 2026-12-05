"""Benchmark reproducible de una consulta de indicadores (E2-12).

Compara la consulta ``a.sql`` tal como está contra la misma consulta con el
filtro de partición (``hecho_cita.anio/mes``) delante del JOIN. Ambas variantes
devuelven el mismo resultado; lo que cambia es cuántos archivos Parquet lee
Spark. El informe y las condiciones están en ``docs/etapa2/rendimiento/informe.md``.

La generación del dataset es determinista y no incluye datos de pacientes. No
usa pandas ni bucles Python para los hechos: todo se calcula en Spark SQL.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

from jobs.indicadores import consultas

FILAS_POR_DEFECTO = 240_000
REPETICIONES = 3
CLINICA = "clinica-norte"
MES = "2026-07"


def _sql_a(clinica: str, mes: str) -> str:
    return consultas._quitar_comentarios(
        consultas._sustituir(consultas.cargar("a"), clinica, mes)
    )


def sql_con_particion(clinica: str, mes: str) -> str:
    """Req: E2-12 — poda de particiones del hecho antes de los JOIN."""
    anio, mes_num = mes.split("-", 1)
    base = _sql_a(clinica, mes)
    marca = f"WHERE dc.identificador = '{clinica}'"
    if marca not in base:
        raise AssertionError(f"no se encontró el filtro base en a.sql: {marca!r}")
    reemplazo = (
        f"{marca}\n"
        f"  AND h.anio = {int(anio)}\n"
        f"  AND h.mes = {int(mes_num)}"
    )
    return base.replace(marca, reemplazo, 1)


def _filas(spark, sql: str) -> list[tuple]:
    return [tuple(fila) for fila in spark.sql(sql).collect()]


def _casi_igual(a, b, lugares: int = 9) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, float) or isinstance(b, float):
        return abs(float(a) - float(b)) < 10 ** (-lugares)
    return a == b


def mismo_resultado(izquierda: list[tuple], derecha: list[tuple]) -> bool:
    """Req: E2-12 — las dos variantes deben devolver exactamente lo mismo."""
    if len(izquierda) != len(derecha):
        return False
    for fila_a, fila_b in zip(sorted(izquierda), sorted(derecha)):
        if len(fila_a) != len(fila_b):
            return False
        if not all(_casi_igual(a, b) for a, b in zip(fila_a, fila_b)):
            return False
    return True


def _sk(valor: str) -> str:
    """Misma clave determinista E0-3 que el resto del pipeline."""
    return hashlib.sha256(valor.encode()).hexdigest()[:16]


def generar_dataset(spark, raiz: Path, filas: int, semilla: int = 0) -> None:
    """Req: E2-12 — estrella E0-3 determinista, particionada por anio/mes."""
    from pyspark.sql import functions as F

    raiz.mkdir(parents=True, exist_ok=True)

    hechos = spark.sql(
        f"""
        WITH base AS (
          SELECT
            id,
            element_at(array('clinica-norte', 'clinica-sur', 'clinica-este'),
                       cast(pmod(id, 3) + 1 AS int)) AS clinica_id,
            cast(2026 AS int) AS anio,
            cast(pmod(id, 12) + 1 AS int) AS mes,
            concat('p', cast(pmod(id, 2) + 1 AS string)) AS profesional_id,
            concat('s', cast(pmod(id, 2) + 1 AS string)) AS servicio_id,
            element_at(array('reservada', 'atendida', 'ausente', 'cancelada', 'reprogramada'),
                       cast(pmod(id, 5) + 1 AS int)) AS estado
          FROM range({int(semilla)}, {int(semilla) + int(filas)})
        ), con_inicio AS (
          SELECT
            base.*,
            to_timestamp(concat('2026-', lpad(cast(mes AS string), 2, '0'),
                                '-15 08:00:00'))
              + cast(pmod(id, 9) AS int) * INTERVAL '1' HOUR AS inicio
          FROM base
        )
        SELECT
          substring(sha2(concat(clinica_id, '|', cast(id AS string)), 256), 1, 16) AS cita_sk,
          concat('c', lpad(cast(id AS string), 8, '0')) AS cita_id,
          clinica_id,
          substring(sha2(concat(clinica_id, '|', clinica_id), 256), 1, 16) AS clinica_sk,
          substring(sha2(concat(clinica_id, '|', profesional_id), 256), 1, 16) AS profesional_sk,
          substring(sha2(concat(clinica_id, '|', servicio_id), 256), 1, 16) AS servicio_sk,
          cast(date_format(creado_en, 'yyyyMMdd') AS int) AS fecha_creacion_sk,
          cast(date_format(inicio, 'yyyyMMdd') AS int) AS fecha_atencion_sk,
          cast(NULL AS string) AS cita_origen_id,
          estado,
          cast(1 AS bigint) AS version_aplicada,
          creado_en,
          inicio,
          inicio + INTERVAL '30' MINUTE AS fin,
          cast(30 AS int) AS duracion_minutos,
          cast((unix_timestamp(inicio) - unix_timestamp(creado_en)) / 3600.0 AS double)
            AS horas_anticipacion,
          anio,
          mes
        FROM (
          SELECT
            con_inicio.*,
            inicio - (cast(pmod(id, 240) + 1 AS int) * INTERVAL '1' HOUR) AS creado_en
          FROM con_inicio
        ) con_marcas
        """
    )
    hechos.write.mode("overwrite").partitionBy("anio", "mes").parquet(
        str(raiz / "hecho_cita")
    )

    clinicas = [
        (_sk(clinica), clinica, clinica, nombre)
        for clinica, nombre in (
            ("clinica-norte", "Clínica Norte"),
            ("clinica-sur", "Clínica Sur"),
            ("clinica-este", "Clínica Este"),
        )
    ]
    spark.createDataFrame(
        clinicas, ["clinica_sk", "clinica_id", "identificador", "nombre"]
    ).write.mode("overwrite").parquet(str(raiz / "dim_clinica"))

    servicios = []
    profesionales = []
    for clinica in ("clinica-norte", "clinica-sur", "clinica-este"):
        for indice, (servicio, especialidad) in enumerate(
            (("s1", "medicina-general"), ("s2", "pediatria")), start=1
        ):
            servicios.append(
                (_sk(f"{clinica}|{servicio}"), servicio, clinica,
                 f"Servicio {indice}", 30, especialidad)
            )
            profesionales.append(
                (_sk(f"{clinica}|p{indice}"), f"p{indice}", clinica, especialidad,
                 None, None, True)
            )

    spark.createDataFrame(
        servicios,
        ["servicio_sk", "servicio_id", "clinica_id", "nombre",
         "duracion_minutos", "especialidad"],
    ).write.mode("overwrite").parquet(str(raiz / "dim_servicio"))

    (
        spark.createDataFrame(
            profesionales,
            schema="profesional_sk string, profesional_id string, clinica_id string, "
                   "especialidad string, vigente_desde timestamp, vigente_hasta timestamp, "
                   "es_actual boolean",
        )
        .withColumn("vigente_desde", F.to_timestamp(F.lit("2026-01-01 00:00:00")))
        .write.mode("overwrite")
        .parquet(str(raiz / "dim_profesional"))
    )

    fechas = spark.sql(
        """
        SELECT
          cast(date_format(fecha, 'yyyyMMdd') AS int) AS fecha_sk,
          fecha,
          year(fecha) AS anio,
          month(fecha) AS mes,
          quarter(fecha) AS trimestre,
          dayofweek(fecha) AS dia_semana,
          dayofweek(fecha) IN (1, 7) AS es_fin_semana
        FROM (
          SELECT explode(sequence(to_date('2026-01-01'), to_date('2026-12-31'),
                                  interval 1 day)) AS fecha
        )
        """
    )
    fechas.write.mode("overwrite").parquet(str(raiz / "dim_fecha"))


def registrar_vistas(spark, raiz: Path) -> None:
    for tabla in ("hecho_cita", "dim_fecha", "dim_clinica", "dim_servicio", "dim_profesional"):
        spark.read.parquet(str(raiz / tabla)).createOrReplaceTempView(tabla)


def _tiempo(spark, sql: str) -> tuple[float, list[tuple]]:
    inicio = time.perf_counter()
    filas = _filas(spark, sql)
    return (time.perf_counter() - inicio) * 1000, filas


def _medir_alternado(
    spark, base: str, poda: str, repeticiones: int
) -> tuple[list[float], list[float], list[tuple], list[tuple]]:
    """Calienta ambas variantes y alterna el orden para no sesgar la caché."""
    base_calentamiento, base_filas = _tiempo(spark, base)
    poda_calentamiento, poda_filas = _tiempo(spark, poda)
    base_tiempos = [base_calentamiento]
    poda_tiempos = [poda_calentamiento]
    for i in range(repeticiones):
        if i % 2 == 0:
            t_base, base_filas = _tiempo(spark, base)
            t_poda, poda_filas = _tiempo(spark, poda)
        else:
            t_poda, poda_filas = _tiempo(spark, poda)
            t_base, base_filas = _tiempo(spark, base)
        base_tiempos.append(t_base)
        poda_tiempos.append(t_poda)
    return base_tiempos, poda_tiempos, base_filas, poda_filas


def _tabla_markdown(etiquetas: list[str], medidas: list[list[float]]) -> str:
    cabecera = "| Variante | Calentamiento (ms) | " + " | ".join(
        f"Corrida {i} (ms)" for i in range(1, len(medidas[0]))
    ) + " | Mediana (ms) | Mín (ms) | Máx (ms) | Dispersión |"
    separador = "|" + "---|" * (len(medidas[0]) + 5)
    lineas = [cabecera, separador]
    for etiqueta, tiempos in zip(etiquetas, medidas):
        calentamiento, corridas = tiempos[0], tiempos[1:]
        mediana = statistics.median(corridas)
        dispersion = (max(corridas) - min(corridas)) / mediana if mediana else 0.0
        lineas.append(
            f"| {etiqueta} | {calentamiento:.1f} | "
            + " | ".join(f"{t:.1f}" for t in corridas)
            + f" | {mediana:.1f} | {min(corridas):.1f} | {max(corridas):.1f} | "
            + f"{dispersion:.1%} |"
        )
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark E2-12 de indicadores")
    parser.add_argument("--filas", type=int, default=FILAS_POR_DEFECTO)
    parser.add_argument("--repeticiones", type=int, default=REPETICIONES)
    parser.add_argument("--semilla", type=int, default=0, help="primer id del generador")
    parser.add_argument("--datos", default="/tmp/medicitas-bench")
    parser.add_argument("--salida", default=None, help="Markdown de resultados")
    parser.add_argument("--planes", default=None, help="Texto con EXPLAIN FORMATTED")
    parser.add_argument("--regenerar", action="store_true")
    args = parser.parse_args(argv)

    from jobs.comun.spark import sesion_prueba

    raiz = Path(args.datos)
    spark = sesion_prueba("medicitas-bench-e2-12")
    try:
        if args.regenerar or not (raiz / "hecho_cita").is_dir():
            generar_dataset(spark, raiz, args.filas, args.semilla)
        registrar_vistas(spark, raiz)
        total = spark.sql("SELECT count(*) AS n FROM hecho_cita").collect()[0].n

        base = _sql_a(CLINICA, MES)
        optimizada = sql_con_particion(CLINICA, MES)

        planes = []
        for etiqueta, sql in (("base", base), ("poda", optimizada)):
            plan = spark.sql(f"EXPLAIN FORMATTED {sql}").collect()[0][0]
            plan = "\n".join(linea.rstrip() for linea in plan.splitlines())
            planes.append(f"### {etiqueta}\n\n{plan}\n")
        if args.planes:
            Path(args.planes).write_text("\n".join(planes), encoding="utf-8")

        base_tiempos, poda_tiempos, base_filas, poda_filas = _medir_alternado(
            spark, base, optimizada, args.repeticiones
        )

        if not mismo_resultado(base_filas, poda_filas):
            print("ERROR: las variantes no devuelven el mismo resultado", file=sys.stderr)
            return 2

        tabla = _tabla_markdown(["base", "poda"], [base_tiempos, poda_tiempos])
        resumen = {
            "unidad": "benchmark",
            "requisito": "E2-12",
            "filas_hecho": int(total),
            "clinica": CLINICA,
            "mes": MES,
            "repeticiones": args.repeticiones,
            "semilla": args.semilla,
            "spark": spark.version,
            "master": spark.sparkContext.master,
            "cpus": os.cpu_count(),
            "host": platform.node(),
            "mismo_resultado": True,
            "tabla": tabla,
        }
        print(json.dumps(resumen, ensure_ascii=False))
        if args.salida:
            Path(args.salida).write_text(
                f"Dataset: {total} hechos; `{CLINICA}` `{MES}`; "
                f"Spark {spark.version} ({spark.sparkContext.master}); "
                f"semilla {args.semilla}; "
                f"{args.repeticiones} corridas medidas tras un calentamiento.\n\n"
                + tabla
                + "\n",
                encoding="utf-8",
            )
        return 0
    finally:
        spark.stop()


if __name__ == "__main__":
    raise SystemExit(main())

"""Job de conciliación de los cuatro indicadores contra esperado.json (E2-9)."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import traceback
from pathlib import Path

from jobs.comun import salida
from jobs.indicadores import agregar, consultas


def _casi_igual(esperado, obtenido, lugares: int = 9) -> bool:
    if esperado is None:
        return obtenido is None
    if obtenido is None:
        return False
    return abs(float(esperado) - float(obtenido)) < 10 ** (-lugares)


def conciliar(spark, esperado: dict, base: str = "") -> tuple[int, list[tuple[str, str, str]]]:
    """Req: E2-9 — compara indicadores agregados con el JSON de control.

    Devuelve fallos como ``(clínica, mes, detalle)`` para contar periodos
    distintos y no descontar dos veces el mismo periodo (m-08). ``base`` es
    ``analitica`` cuando se lee el warehouse y vacío para vistas del control.
    """
    fallos: list[tuple[str, str, str]] = []
    for bloque in esperado.get("indicadores", []):
        clinica = bloque["clinica"]
        mes = bloque["mes"]
        fa = agregar.filas_a_dicts(consultas.ejecutar(spark, "a", clinica, mes, base))
        fb = agregar.filas_a_dicts(consultas.ejecutar(spark, "b", clinica, mes, base))
        fc = agregar.filas_a_dicts(consultas.ejecutar(spark, "c", clinica, mes, base))
        fd = agregar.filas_a_dicts(consultas.ejecutar(spark, "d", clinica, mes, base))

        conteo = agregar.agregar_conteo(fa)
        if conteo != bloque["conteo"]:
            fallos.append(
                (clinica, mes, f"{clinica} {mes} conteo {conteo} != {bloque['conteo']}")
            )

        for campo, filas, fn in (
            ("ausentismo", fb, agregar.agregar_ausentismo),
            ("cancelacion", fc, agregar.agregar_cancelacion),
            ("anticipacion_horas", fd, agregar.agregar_anticipacion),
        ):
            valor = fn(filas)
            if not _casi_igual(bloque[campo], valor):
                fallos.append(
                    (
                        clinica,
                        mes,
                        f"{clinica} {mes} {campo} {valor} != {bloque[campo]}",
                    )
                )

    discrepancias = len(fallos)
    ok = discrepancias == 0
    return (0 if ok else 2), fallos


def cargar_esperado(ruta: Path) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def _spark_desde_warehouse(warehouse: Path):
    from jobs.comun.spark import sesion_desde_warehouse

    return sesion_desde_warehouse(warehouse)


def _tablas_listas(spark) -> bool:
    try:
        spark.sql("SELECT 1 FROM analitica.hecho_cita LIMIT 1")
        return True
    except Exception:
        return False


def main(argv: list[str] | None = None) -> None:
    """Req: E2-9 — CLI E0-4: una línea JSON y código 0/2/3."""
    parser = argparse.ArgumentParser(description="Conciliación de indicadores E2-9")
    parser.add_argument(
        "--esperado",
        default="control/esperado.json",
        help="Ruta al esperado.json (relativa a cwd etapa2/)",
    )
    parser.add_argument(
        "--warehouse",
        default=None,
        help="Directorio warehouse Parquet (ETL_WAREHOUSE_DIR); si falta, usa control",
    )
    args = parser.parse_args(argv)

    ruta = Path(args.esperado)
    if not ruta.is_file():
        salida.imprimir(
            {
                "unidad": "indicadores",
                "estado": "error",
                "detalle": f"no existe {ruta}",
            }
        )
        salida.terminar(salida.EXIT_INFRA)

    from jobs.comun.spark import hadoop_listo

    if not shutil.which("java") or not hadoop_listo():
        salida.imprimir(
            {
                "unidad": "indicadores",
                "estado": "error",
                "detalle": "Java o HADOOP_HOME/winutils no disponible",
            }
        )
        salida.terminar(salida.EXIT_INFRA)

    try:
        from pyspark.sql import SparkSession  # noqa: F401
    except ImportError:
        salida.imprimir(
            {
                "unidad": "indicadores",
                "estado": "error",
                "detalle": "pyspark no instalado",
            }
        )
        salida.terminar(salida.EXIT_INFRA)

    esperado = cargar_esperado(ruta)
    n_periodos = len(esperado.get("indicadores", []))

    spark = None
    try:
        warehouse = Path(args.warehouse) if args.warehouse else None
        if warehouse is not None:
            if not warehouse.is_dir():
                salida.imprimir(
                    {
                        "unidad": "indicadores",
                        "estado": "error",
                        "detalle": f"warehouse inexistente: {warehouse}",
                    }
                )
                salida.terminar(salida.EXIT_INFRA)
            spark = _spark_desde_warehouse(warehouse)
            if not _tablas_listas(spark):
                salida.imprimir(
                    {
                        "unidad": "indicadores",
                        "estado": "error",
                        "detalle": (
                            "el warehouse no tiene analitica.hecho_cita; "
                            "no se concilia contra el oráculo"
                        ),
                    }
                )
                salida.terminar(salida.EXIT_INFRA)
            base = "analitica"
        else:
            # m-02: el CLI de producción no importa el oráculo de pruebas.
            # Conciliar el control = publicar el lote de control por el
            # pipeline (o con publicar_fixture bajo E2_SOLO_PRUEBAS) y
            # verificar con --warehouse; las vistas del oráculo solo existen
            # dentro de la sesión de la suite que las crea.
            salida.imprimir(
                {
                    "unidad": "indicadores",
                    "estado": "error",
                    "detalle": (
                        "falta --warehouse: el verificador no crea vistas del "
                        "oráculo; concilie contra el warehouse publicado"
                    ),
                }
            )
            salida.terminar(salida.EXIT_INFRA)

        codigo, fallos = conciliar(spark, esperado, base)
        detalle = "; ".join(fallo[2] for fallo in fallos[:5])
        if len(fallos) > 5:
            detalle += f" (+{len(fallos) - 5} más)"
        periodos_fallidos = {(clinica, mes) for clinica, mes, _ in fallos}
        salida.imprimir(
            {
                "unidad": "indicadores",
                "periodos": n_periodos,
                "conciliados": n_periodos - len(periodos_fallidos),
                "discrepancias": len(fallos),
                "estado": "ok" if codigo == 0 else "discrepancia",
                "detalle": detalle,
            }
        )
        salida.terminar(codigo)
    except Exception as exc:  # noqa: BLE001
        salida.imprimir(
            {
                "unidad": "indicadores",
                "estado": "error",
                "detalle": str(exc),
                "traza": traceback.format_exc(limit=3),
            }
        )
        salida.terminar(salida.EXIT_INFRA)
    finally:
        if spark is not None:
            spark.stop()


if __name__ == "__main__":
    # Permite ejecutar con cwd etapa2/
    etapa2 = Path(__file__).resolve().parents[2]
    if str(etapa2) not in sys.path:
        sys.path.insert(0, str(etapa2))
    main()
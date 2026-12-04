"""DAG diario del ETL MediCitas (Req: E2-6).

Encadena los CLI E0-4 con ``BashOperator`` y deja la línea JSON de contadores
en XCom (``do_xcom_push=True``). Cada tarea es un subproceso en el contenedor
airflow, con ``HIVE_METASTORE_URI`` apuntando al Metastore compartido (sin esa
variable, ``jobs.comun.spark`` cae a un Derby local por contenedor).

- **validar** invoca ``jobs.publicacion.publicar --dry-run``: valida el
  preparado y no aplica nada (E0-4, confirmado en ``publicar.py``).
- **registrar** aplica el DDL CR-8 y registra particiones en el Metastore:
  publicar mueve Parquet por archivos y el catálogo no se entera solo.
- **cerrar_lectura** / **abrir_lectura** (B-02): detienen y reanudan
  ``spark-thrift`` alrededor de publicar+registrar. Los datasets de Superset
  ya miran ``estado_publicacion``; Thrift directo y SQL Lab no, así que el
  servicio se apaga durante esa ventana. ``abrir_lectura`` usa
  ``trigger_rule=all_done`` para reabrir aunque la publicación falle.
- Sin ``params.hasta``: ningún CLI lo consume y el reproceso de un periodo se
  hace con ``params.lote``/``params.desde`` (decisión D5).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.bash import BashOperator

# El JSON de XCom va entre comillas simples: con comillas dobles, las del
# propio JSON cortaban el argumento y el lote llegaba vacío (lección I-2).
_LOTE_DESDE_XCOM = (
    "$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])[\"lote\"])' "
    "'{{ ti.xcom_pull(task_ids='extraer') }}')"
)

_LOTE_O_PARAM = (
    "{% if params.lote %}{{ params.lote }}{% else %}"
    + _LOTE_DESDE_XCOM
    + "{% endif %}"
)

# R3 / MA-D20: si existe el marker, el attempt falla una vez y lo borra.
# Sin marker es no-op. La suite lo usa para demostrar retries del SequentialExecutor.
_FAIL_ONCE = (
    "python -c 'from pathlib import Path; import sys; "
    'p=Path("/data/warehouse/_estado/e2_airflow_fail_once"); '
    "(p.unlink(), sys.exit(1)) if p.exists() else None' && "
)

with DAG(
    dag_id="etl_medicitas",
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    params={"lote": None, "desde": None, "conciliar": False},
    default_args={
        "retries": 2,
        # 10s: permite demostrar el reintento en etapa2-test sin esperar minutos.
        "retry_delay": timedelta(seconds=10),
    },
    doc_md=__doc__,
) as dag:
    extraer = BashOperator(
        task_id="extraer",
        dag=dag,
        do_xcom_push=True,
        bash_command=(
            "python -m jobs.extraccion.extraer"
            "{% if params.lote %} --lote {{ params.lote }}{% endif %}"
            "{% if params.desde %} --desde {{ params.desde }}{% endif %}"
        ),
    )

    transformar = BashOperator(
        task_id="transformar",
        dag=dag,
        do_xcom_push=True,
        bash_command=f"python -m jobs.transformacion.procesar --lote {_LOTE_O_PARAM}",
    )

    validar = BashOperator(
        task_id="validar",
        dag=dag,
        do_xcom_push=True,
        bash_command=(
            f"python -m jobs.publicacion.publicar --lote {_LOTE_O_PARAM} --dry-run"
        ),
    )

    cerrar_lectura = BashOperator(
        task_id="cerrar_lectura",
        dag=dag,
        do_xcom_push=True,
        bash_command="python -m jobs.publicacion.lectura_externa cerrar",
    )

    publicar = BashOperator(
        task_id="publicar",
        dag=dag,
        do_xcom_push=True,
        bash_command=f"python -m jobs.publicacion.publicar --lote {_LOTE_O_PARAM}",
    )

    registrar = BashOperator(
        task_id="registrar",
        dag=dag,
        do_xcom_push=True,
        bash_command="python -m jobs.catalogo.registrar",
    )

    abrir_lectura = BashOperator(
        task_id="abrir_lectura",
        dag=dag,
        do_xcom_push=True,
        # Aunque publicar/registrar fallen, Thrift tiene que volver: si no,
        # Superset queda a oscuras hasta un reinicio manual.
        trigger_rule="all_done",
        bash_command="python -m jobs.publicacion.lectura_externa abrir",
    )

    verificar = BashOperator(
        task_id="verificar",
        dag=dag,
        do_xcom_push=True,
        # D7: conciliar contra esperado.json solo tiene sentido con el lote
        # del control; un lote real del OLTP no tiene esperado en ese archivo.
        bash_command=(
            _FAIL_ONCE
            + "{% if params.conciliar %}"
            "python -m jobs.indicadores.verificar --esperado control/esperado.json "
            "--warehouse \"${ETL_WAREHOUSE_DIR:-/data/warehouse}\""
            "{% else %}"
            "echo '{\"unidad\": \"indicadores\", \"estado\": \"omitido\", "
            "\"detalle\": \"lote sin esperado de control\"}'"
            "{% endif %}"
        ),
    )

    (
        extraer
        >> transformar
        >> validar
        >> cerrar_lectura
        >> publicar
        >> registrar
        >> abrir_lectura
        >> verificar
    )
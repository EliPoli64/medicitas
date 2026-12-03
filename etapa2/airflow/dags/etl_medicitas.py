"""DAG diario del ETL MediCitas (Req: E2-6).

Encadena los CLI E0-4 con ``BashOperator`` y deja la línea JSON de contadores
en XCom (``do_xcom_push=True``). Cada tarea es un subproceso en el contenedor
airflow, con ``HIVE_METASTORE_URI`` apuntando al Metastore compartido (sin esa
variable, ``jobs.comun.spark`` cae a un Derby local por contenedor).

- **validar** invoca ``jobs.publicacion.publicar --dry-run``: valida el
  preparado y no aplica nada (E0-4, confirmado en ``publicar.py``).
- **registrar** aplica el DDL CR-8 y registra particiones en el Metastore:
  publicar mueve Parquet por archivos y el catálogo no se entera solo.
- Sin ``params.hasta``: ningún CLI lo consume y el reproceso de un periodo se
  hace con ``params.lote``/``params.desde`` (decisión D5).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.bash import BashOperator

_LOTE_DESDE_XCOM = (
    "$(python3 -c \"import json,sys; print(json.loads(sys.argv[1])['lote'])\" "
    "\"{{ ti.xcom_pull(task_ids='extraer') }}\")"
)

_LOTE_O_PARAM = (
    "{% if params.lote %}{{ params.lote }}{% else %}"
    + _LOTE_DESDE_XCOM
    + "{% endif %}"
)

with DAG(
    dag_id="etl_medicitas",
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    params={"lote": None, "desde": None},
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
    },
    doc_md=__doc__,
) as dag:
    extraer = BashOperator(
        task_id="extraer",
        dag=dag,
        do_xcom_push=True,
        bash_command=(
            "python -m jobs.extraccion.extraer "
            "--lote {{ params.lote or 'auto' }}"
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

    verificar = BashOperator(
        task_id="verificar",
        dag=dag,
        do_xcom_push=True,
        bash_command="python -m jobs.indicadores.verificar --esperado control/esperado.json",
    )

    extraer >> transformar >> validar >> publicar >> registrar >> verificar
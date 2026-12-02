"""DAG diario del ETL MediCitas (Req: E2-6).

Esqueleto MA-6: encadena los CLI E0-4 con ``BashOperator`` y deja la línea JSON
de contadores en XCom (``do_xcom_push=True``). En el worker, ejecutar con
``PYTHONPATH`` apuntando a ``etapa2/`` (p. ej. montar el repo y
``export PYTHONPATH=/opt/medicitas/etapa2``).

- **validar** invoca ``jobs.publicacion.publicar --dry-run``: revisa staging sin
  aplicar cambios al warehouse (Cristian debe confirmar esa semántica en E0-4).
- **transformar** y **publicar** dependen de los CLI de Cristian (E0-4 pendientes).
- El servicio Airflow **aún no** está en Compose (E0-5 esqueleto).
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
    params={"lote": None, "desde": None, "hasta": None},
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

    verificar = BashOperator(
        task_id="verificar",
        dag=dag,
        do_xcom_push=True,
        bash_command="python -m jobs.indicadores.verificar --esperado control/esperado.json",
    )

    extraer >> transformar >> validar >> publicar >> verificar
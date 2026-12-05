# Airflow — DAG `etl_medicitas` (E2-6 / MA-6)

Orquestación del pipeline OLAP encadenando los CLI del contrato [E0-4](../contratos.md#e0-4--cli-y-línea-de-resultado).
El código vive en [`etapa2/airflow/dags/etl_medicitas.py`](../../../etapa2/airflow/dags/etl_medicitas.py).

## Cadena de tareas

Programación `@daily`, `catchup=False`, `max_active_runs=1`, `retries=2` y
`retry_delay` de 10 s (heredados por `default_args`; MA-D20: delay corto para
demostrar el reintento en `etapa2-test` sin esperar minutos). Schedule + retry
reales: `test_E2_6_corrida_programada_reintenta_tras_falla` (`E2_AIRFLOW_R3=1`).

| Tarea | CLI E0-4 (`python -m …`) |
|-------|--------------------------|
| `extraer` | `jobs.extraccion.extraer --lote … [--desde …]` |
| `transformar` | `jobs.transformacion.procesar --lote …` |
| `validar` | `jobs.publicacion.publicar --lote … --dry-run` |
| `cerrar_lectura` | `jobs.publicacion.lectura_externa cerrar` (B-02) |
| `publicar` | `jobs.publicacion.publicar --lote …` |
| `registrar` | `jobs.catalogo.registrar` (DDL CR-8 + particiones en el Metastore compartido) |
| `abrir_lectura` | `jobs.publicacion.lectura_externa abrir` (`trigger_rule=all_done`) |
| `verificar` | `jobs.indicadores.verificar --esperado … --warehouse …` si `params.conciliar` |

Dependencias: `extraer → … → validar → cerrar_lectura → publicar → registrar → abrir_lectura → verificar`.
`registrar` va después de `publicar` porque publicar mueve Parquet por archivos
y el Metastore no descubre particiones solo; el contenedor airflow trae
`HIVE_METASTORE_URI=thrift://hive-metastore:9083` (sin esa variable,
`jobs.comun.spark` cae a un Derby local por contenedor).

Cada paso es un `BashOperator` con `do_xcom_push=True`: la **última línea JSON**
de stdout (contadores E0-4) queda en XCom para la tarea siguiente. En
`transformar`, `validar` y `publicar`, el lote sale de `params.lote` o, si no
viene, se parsea el JSON devuelto por `extraer` vía plantilla Jinja + `python3 -c`.

## Parámetros DAG (`params`)

| Parámetro | Uso |
|-----------|-----|
| `lote` | ID fijo; si es `null`, `extraer` usa `auto`. Sobrescribe el lote tomado del XCom de `extraer` en tareas posteriores. |
| `desde` | ISO opcional solo en `extraer` (`--desde`). Reproceso / backfill sin editar el DAG. |

Sin `params.hasta` en el DAG (decisión D5): la UI mantiene `lote`/`desde` para
el reproceso. El CLI `extraer` sí acepta `--hasta` para reprocesos manuales
(fuera del DAG), acotado al reloj de la base; si se quiere exponer en Airflow,
es un cambio de una línea y D5 se revisa.

Ejemplo de disparo manual (cuando exista la UI o la CLI de Airflow): `lote="2026-01-15T00:00:00Z_auto"`, `desde="2026-01-14T00:00:00Z"`.

## Qué está probado

- [`etapa2/tests/test_dag.py`](../../../etapa2/tests/test_dag.py): carga el módulo del
  DAG **sin** instalar Apache Airflow (stubs de `DAG` y `BashOperator`).
- Comprueba `dag_id`, `max_active_runs=1`, `retries=2`, `schedule=@daily`,
  `retry_delay=10s`, sonda fail-once en `verificar`, params `lote`/`desde`/`conciliar`,
  orden de la cadena (con `cerrar_lectura`/`abrir_lectura`), `--dry-run` solo en
  `validar`, y `do_xcom_push` en todas.
- **Manual + OLTP:** `test_E2_6_corrida_dag_real_lote_oltp` (`E2_DAG_REAL=1`).
- **Programada + reintento (R3 / MA-D20):**
  `test_E2_6_corrida_programada_reintenta_tras_falla` (`E2_AIRFLOW_R3=1`) vence
  `next_dagrun`; el scheduler crea `scheduled__*` (`external_trigger=0`);
  `verificar` falla una vez y queda con `try_number>=2`.
- `test_E2_7_catalogo_compartido_tras_reiniciar`: DDL CR-8 en el Metastore compartido.

### Corridas de punta a punta (I-2 / D7)

- **Conciliación (CA6):** control por CLI del DAG;
  `test_E2_6_corrida_completa_concilia_y_publica`.
- **Real (OLTP):** trigger manual con `desde=2020-01-01`, `conciliar=false`;
  warehouse vacío antes (no mezclar con el universo del control).

Resueltos: `validar` = `publicar --dry-run`; `params.hasta` retirado (D5);
despausa al arrancar; B-02 pausa Thrift alrededor de publicar+registrar.

## Ejecución en Compose

- El servicio `airflow` monta `mc_raw` y `mc_warehouse` en `/data/raw` y
  `/data/warehouse` (mismas rutas que los jobs) y trae `PYTHONPATH=/opt/etapa2`.
- B-02 monta `/var/run/docker.sock`. En Fedora con SELinux (Enforcing) el
  servicio lleva `security_opt: label=disable`: sin eso el socket da `EACCES`
  dentro del contenedor y `cerrar_lectura`/`abrir_lectura` fallan.
- Puerto host: `${AIRFLOW_PORT}` (defecto **8081**, distinto de la API en 8080).
- `verificar` asume **cwd** bajo `etapa2/` para resolver `control/esperado.json`.

Referencias: [contratos.md](../contratos.md), [ROADMAP](../../harness/ROADMAP.md) (E2-6, E2-11).
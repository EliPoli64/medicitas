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
| `publicar` | `jobs.publicacion.publicar --lote …` |
| `registrar` | `jobs.catalogo.registrar` (DDL CR-8 + particiones en el Metastore compartido) |
| `verificar` | `jobs.indicadores.verificar --esperado control/esperado.json` |

Dependencias lineales: `extraer → transformar → validar → publicar → registrar → verificar`.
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
- Comprueba `dag_id`, `max_active_runs=1`, `retries=2`, params `lote`/`desde`,
  orden topológico de las seis tareas, módulos CLI en cada comando, `--dry-run` solo
  en `validar`, ruta `control/esperado.json` en `verificar`, y `do_xcom_push` en todas.
- `test_E2_7_catalogo_compartido_tras_reiniciar` (infraestructura): el DDL CR-8
  queda registrado en el Metastore compartido y sobrevive a reinicios.

## Qué no está probado / pendiente

### Hecho (verificado)

1. **Gate completo** `./scripts/gate.sh` en verde (**2026-12-01**).
2. **DAG en Airflow real:** el servicio `airflow` carga `etl_medicitas`; tarea
   `extraer` ejecutada con éxito (**1597** filas leídas en la corrida documentada).

### Pendientes de prueba

**Corrida completa verificada (I-2, 2026-12-03)** en dos modos, porque son dos
evidencias distintas (decisión D7):

- **Conciliación (CA6):** lotes del control (`historico` + `incremental`)
  procesados, validados, publicados y registrados por la cadena de CLI del DAG;
  `verificar --warehouse` concilia contra `esperado.json` y el conteo por
  Thrift coincide con el oráculo (`test_E2_6_corrida_completa_concilia_y_publica`).
- **Real (OLTP):** el DAG disparado en Airflow con `desde=2020-01-01` y
  `conciliar=false` corre las seis tareas en verde y deja `ultima_carga` con el
  lote real (`test_E2_6_corrida_dag_real_lote_oltp`, etapa final de
  `etapa2-test`). Corre desde warehouse vacío: mezclar el universo del control
  con el del OLTP rompe la validación de referencias de `publicar`, porque cada
  lote trae el snapshot completo de **su** origen.

Resueltos: `validar` = `publicar --dry-run` está confirmado en el código E0-4
(`publicar.py`: valida el preparado y no aplica nada); `params.hasta` se retiró
del DAG (decisión D5), pero el CLI `extraer` sí lo soporta para reproceso manual;
el DAG se despausa solo al arrancar el servicio (Airflow los crea en pausa) y
trae healthcheck.

## Ejecución en Compose

- El servicio `airflow` monta `mc_raw` y `mc_warehouse` en `/data/raw` y
  `/data/warehouse` (mismas rutas que los jobs) y trae `PYTHONPATH=/opt/etapa2`.
- Puerto host: `${AIRFLOW_PORT}` (defecto **8081**, distinto de la API en 8080).
- `verificar` asume **cwd** bajo `etapa2/` para resolver `control/esperado.json`.

Referencias: [contratos.md](../contratos.md), [ROADMAP](../../harness/ROADMAP.md) (E2-6, E2-11).
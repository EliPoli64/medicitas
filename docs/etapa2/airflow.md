# Airflow — DAG `etl_medicitas` (E2-6 / MA-6)

Orquestación del pipeline OLAP encadenando los CLI del contrato [E0-4](contratos.md#e0-4--cli-y-línea-de-resultado).
El código vive en [`etapa2/airflow/dags/etl_medicitas.py`](../../etapa2/airflow/dags/etl_medicitas.py).

## Cadena de tareas

Programación `@daily`, `catchup=False`, `max_active_runs=1`, `retries=2` y
`retry_delay` de 5 minutos (heredados por `default_args`).

| Tarea | CLI E0-4 (`python -m …`) |
|-------|--------------------------|
| `extraer` | `jobs.extraccion.extraer --lote … [--desde …]` |
| `transformar` | `jobs.transformacion.procesar --lote …` |
| `validar` | `jobs.publicacion.publicar --lote … --dry-run` |
| `publicar` | `jobs.publicacion.publicar --lote …` |
| `verificar` | `jobs.indicadores.verificar --esperado control/esperado.json` |

Dependencias lineales: `extraer → transformar → validar → publicar → verificar`.

Cada paso es un `BashOperator` con `do_xcom_push=True`: la **última línea JSON**
de stdout (contadores E0-4) queda en XCom para la tarea siguiente. En
`transformar`, `validar` y `publicar`, el lote sale de `params.lote` o, si no
viene, se parsea el JSON devuelto por `extraer` vía plantilla Jinja + `python3 -c`.

## Parámetros DAG (`params`)

| Parámetro | Uso |
|-----------|-----|
| `lote` | ID fijo; si es `null`, `extraer` usa `auto`. Sobrescribe el lote tomado del XCom de `extraer` en tareas posteriores. |
| `desde` | ISO opcional solo en `extraer` (`--desde`). Reproceso / backfill sin editar el DAG. |
| `hasta` | Reservado en `params`; **aún no** se enlaza a ningún flag CLI. |

Ejemplo de disparo manual (cuando exista la UI o la CLI de Airflow): `lote="2026-01-15T00:00:00Z_auto"`, `desde="2026-01-14T00:00:00Z"`.

## Qué está probado

- [`etapa2/tests/test_dag.py`](../../etapa2/tests/test_dag.py): carga el módulo del
  DAG **sin** instalar Apache Airflow (stubs de `DAG` y `BashOperator`).
- Comprueba `dag_id`, `max_active_runs=1`, `retries=2`, params `lote`/`desde`/`hasta`,
  orden topológico de las cinco tareas, módulos CLI en cada comando, `--dry-run` solo
  en `validar`, ruta `control/esperado.json` en `verificar`, y `do_xcom_push` en todas.

## Qué no está probado / pendiente

### Hecho (verificado)

1. **Gate completo** `./scripts/gate.sh` en verde (**2026-12-01**).
2. **DAG en Airflow real:** el servicio `airflow` carga `etl_medicitas`; tarea
   `extraer` ejecutada con éxito (**1597** filas leídas en la corrida documentada).

### Pendientes de prueba

1. **Corrida completa del DAG** `extraer → transformar → validar → publicar →
   verificar`: faltan CLI de transformación/publicación (frente B, Cristian).
2. Confirmar que `validar` = `publicar --dry-run` coincide con la semántica E0-4
   (Cristian).
3. `params.hasta` del DAG está reservado; ningún CLI lo consume aún.

- El DAG ya invoca transformar/publicar; fallará en esas tareas hasta que exista
  la implementación E0-4 del frente B.

## Ejecución futura (esqueleto E0-5)

Cuando el servicio `airflow` del [contrato E0-5](contratos.md#esqueleto-completo-pendiente-del-compose-del-docente)
esté en Compose:

- Montaje: bind `etapa2/airflow/dags` → carpeta de DAGs del contenedor; volúmenes
  `mc_raw` y `mc_warehouse` en `/data/raw` y `/data/warehouse` (mismas rutas que los jobs).
- Puerto host: `${AIRFLOW_PORT}` (defecto **8081**, distinto de la API en 8080).
- En el worker, **`PYTHONPATH`** debe incluir la raíz `etapa2/` del repo (p. ej.
  `export PYTHONPATH=/opt/medicitas/etapa2`). Los operadores ya usan
  `python -m jobs.<módulo>`.
- `verificar` asume **cwd** bajo `etapa2/` para resolver `control/esperado.json`
  (alinear con E0-4 o fijar `working_dir` en el operador cuando se cablee Compose).

Referencias: [contratos.md](contratos.md), [ROADMAP](../harness/ROADMAP.md) (E2-6, E2-11).
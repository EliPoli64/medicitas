# Etapa 2 — capa analítica (OLAP)

Runtime local vía Docker Compose. El host (sobre todo Windows) **no** instala
JDK/Hadoop/PySpark: las pruebas Spark corren en el servicio `spark`.

## Estado del Compose

| Pieza | Estado |
|-------|--------|
| OLTP (db, api, keycloak, redis, seed) | Etapa 1 |
| `etl-init` + volúmenes `mc_raw` / `mc_warehouse` | MA-1 lite |
| Servicio `spark` (jobs y tests) | MA-1 lite |
| Servicio `airflow` (2.10.4, SequentialExecutor + SQLite, puerto 8081) | MA-1 lite: DAG `etl_medicitas` carga sin errores; tarea `extraer` probada en real (1597 leídas) |
| `metastore-db` + `hive-metastore` (`apache/hive:3.1.3`, Thrift 9083, sin puerto de host) | MA-1: metadatos en Postgres (`mc_metastore`); la URI del warehouse es `/data/warehouse` y el metastore no monta ese volumen |
| Spark Thrift, Superset | pendiente (siguiente slice MA-1) |

Contrato de rutas y variables: [`docs/etapa2/contratos.md`](../docs/etapa2/contratos.md) (E0-5).
Rutas en código: `jobs/comun/volumenes.py` (`/data/raw`, `/data/warehouse`).

## Comandos

Linux / macOS / **Git Bash**:

```bash
cp .env.example .env          # si aún no hay .env; añade el bloque ETL_*
./scripts/etapa2-up.sh
./scripts/etapa2-test.sh
```

**PowerShell (Windows):** no uses `./scripts/*.sh` — Windows abre el `.sh` en el
editor. Usa los wrappers:

```powershell
Copy-Item .env.example .env   # solo la primera vez
.\scripts\etapa2-up.ps1
.\scripts\etapa2-test.ps1
```

Jobs (igual en ambos):

```bash
docker compose --profile etl run --rm spark \
  python -m jobs.extraccion.extraer --lote auto
docker compose --profile etl run --rm spark \
  python -m jobs.indicadores.verificar --esperado control/esperado.json
```

Prueba de la tarea `extraer` del DAG (Airflow real, no solo unittest):

```bash
docker compose --profile etl run --rm airflow \
  airflow tasks test etl_medicitas extraer 2026-12-01
```

Limpieza de volúmenes ETL (cuidado: borra lotes y warehouse):

```bash
docker compose --profile etl down
docker volume rm medicitas_mc_raw medicitas_mc_warehouse medicitas_mc_metastore   # nombre según COMPOSE_PROJECT_NAME
```

## Criterio rápido

`etapa2-test` debe reportar `Ran 64 tests` y `OK` **sin** `skipped` en los
`test_E2_9_*`. Si en el host Windows ves skips, estás fuera del contenedor.

## Versiones fijadas (mínimo propio)

- Python 3.11, OpenJDK 17, PySpark 3.5.10, JDBC PostgreSQL 42.7.4 en las
  imágenes que construimos (`etapa2/Dockerfile`: `spark` y `airflow`).
- Hive Metastore: imagen oficial `apache/hive:3.1.3`. Trae **JDK 8** propio;
  el JDK 17 no aplica a esa imagen (excepción aceptada: Hive 4 no sirve de
  metastore para Spark 3.5).
- `metastore-db`: Postgres 13. El JDBC que trae la imagen Hive es 9.4 y solo
  autentica con md5; un Postgres más nuevo (SCRAM) no conecta.

Cuando llegue el Compose del docente, se alinean estas versiones sin cambiar
las rutas `/data/raw` y `/data/warehouse`.

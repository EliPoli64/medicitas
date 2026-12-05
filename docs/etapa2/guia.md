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
| `metastore-db` + `hive-metastore` (`apache/hive:3.1.3`, Thrift 9083, sin puerto de host) | MA-1: metadatos en Postgres (`mc_metastore`); monta `mc_warehouse` en `/data/warehouse` porque Hive 3 valida el `LOCATION` en ese proceso |
| `spark-thrift` (HiveServer2 de la imagen `spark`, `127.0.0.1:10000`) | MA-1: consulta por nombre contra el metastore; monta `mc_raw` y `mc_warehouse` |
| `superset` (`apache/superset:4.1.4`, puerto `${SUPERSET_PORT:-8088}`) | MA-2: bootstrap al arrancar; metadatos en `mc_superset`; conexión `analitica` contra Thrift. No toca el OLTP |

Contrato de rutas y variables: [`docs/etapa2/contratos.md`](contratos.md) (E0-5).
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

> **Carga inicial desde cero:** si ya existe `mc_raw`/`mc_warehouse` (por
> ejemplo, corriste `etapa2-test` o una carga anterior), `extraer` reutiliza el
> lote `carga-inicial` viejo y `publicar` puede fallar con
> `hechos.clinica_sk sin referencia en dim_clinica`. Antes de la primera carga:
> `docker compose --profile etl down -v`.

```bash
# 1) Carga inicial desde el OLTP (histórica e incremental)
docker compose --profile etl run --rm spark \
  python -m jobs.extraccion.extraer --desde 2020-01-01T00:00:00Z --lote carga-inicial
docker compose --profile etl run --rm spark \
  python -m jobs.transformacion.procesar --lote carga-inicial
docker compose --profile etl run --rm spark \
  python -m jobs.publicacion.publicar --lote carga-inicial
docker compose --profile etl run --rm spark \
  python -m jobs.catalogo.registrar

# 2) En adelante, el DAG diario (extrae, transforma, valida, publica, registra)
docker compose exec airflow airflow dags trigger etl_medicitas

# 3) Conciliación contra el control solo en pruebas
docker compose --profile etl run --rm spark \
  python -m jobs.indicadores.verificar --esperado control/esperado.json \
  --warehouse /data/warehouse
```

Los comandos `run spark` arrancan `hive-metastore` por dependencia de Compose.
Si usas `--no-deps`, el Metastore tiene que estar arriba antes o el job falla
con `UnknownHostException: hive-metastore` (solo resuelve en la red interna).

`etapa2-up` **no** publica ninguna fixture: el warehouse arranca vacío y lo
puebla el DAG (decisión D2). `jobs.indicadores.publicar_fixture` es una ayuda
exclusiva de pruebas: exige `E2_SOLO_PRUEBAS=1` o `E2_INFRA=1` y reemplaza la
base `analitica` con el oráculo del control. No lo uses sobre un warehouse real.

Prueba de la tarea `extraer` del DAG (Airflow real, no solo unittest):

```bash
docker compose --profile etl run --rm airflow \
  airflow tasks test etl_medicitas extraer 2026-12-01
```

Limpieza de volúmenes ETL (cuidado: borra lotes y warehouse):

```bash
docker compose --profile etl down
docker volume rm medicitas_mc_raw medicitas_mc_warehouse medicitas_mc_metastore medicitas_mc_superset   # nombre según COMPOSE_PROJECT_NAME
```

## Criterio rápido

`etapa2-test` debe reportar del orden de `Ran 131 tests` y `OK` (**sin**
`skipped` en los `test_E2_9_*`, `test_E2_10_*` ni en `test_E2_7_*`; algunos
skips de entorno —p. ej. sin bash en un caso I-05— son tolerables). Las
etapas finales (DAG real, CA2, SCD2 OLTP, R3 schedule+retry) van aparte y
también deben quedar `OK`. Si en el host Windows ves muchos skips de Spark,
estás fuera del contenedor.

## Versiones fijadas (mínimo propio)

- Python 3.11, OpenJDK 17, PySpark 3.5.10, JDBC PostgreSQL 42.7.4 en las
  imágenes que construimos (`etapa2/Dockerfile`: `spark` y `airflow`).
- Hive Metastore: imagen oficial `apache/hive:3.1.3`. Trae **JDK 8** propio;
  el JDK 17 no aplica a esa imagen (excepción aceptada: Hive 4 no sirve de
  metastore para Spark 3.5).
- `metastore-db`: Postgres 13. El JDBC que trae la imagen Hive es 9.4 y solo
  autentica con md5; un Postgres más nuevo (SCRAM) no conecta.
- `spark-thrift`: la misma imagen (cliente Hive 2.3.9 de Spark 3.5). El wheel
  no trae `sbin/start-thriftserver.sh`; el target `spark` lo añade y arranca
  `HiveThriftServer2` en primer plano. Puerto de host solo en `127.0.0.1`.
- Superset: imagen oficial `apache/superset:4.1.4` (`superset version` → 4.1.4)
  más PyHive 0.7.0. El handshake SASL usa `pure-sasl` (módulo `sasl.py` propio);
  no se compila libsasl2. Metadatos en SQLite sobre `mc_superset`.
- El metastore corre como uid 1000 y `mc_warehouse` queda `root:755`: puede
  validar un `LOCATION` que ya existe y no puede crear directorios nuevos ahí.
  La sonda E2-7 deja la base en `/tmp` y la tabla externa en el warehouse.

- Airflow: imagen construida en `etapa2/Dockerfile` (2.10.4, SequentialExecutor + SQLite).

Cuando llegue el Compose del docente, se alinean estas versiones sin cambiar
las rutas `/data/raw` y `/data/warehouse`.

## Flujo recomendado (MA-1 / E2-11)

1. `.\scripts\etapa2-up.ps1` (o `./scripts/etapa2-up.sh`): un `docker compose up --build -d`
   y espera de salud. El warehouse queda vacío.
2. Carga inicial con los CLI (ver arriba) o dispara el DAG; después consulta por
   Thrift/Superset.
3. `.\scripts\etapa2-test.ps1`: publica el control por el pipeline real y corre
   la suite con `E2_INFRA=1` (infra, dashboard y aislamiento sin `skip`).

## CA1 · Instalación limpia y persistencia (E2-11)

Proyecto Compose **aparte** (`COMPOSE_PROJECT_NAME=mc_ca1`, puertos alternos en `.env` temporal
**no** versionado; no tocar volúmenes `medicitas_*` del repo principal).

| Paso | Comando / comprobación | Resultado |
|------|------------------------|-----------|
| 1 | `docker compose --env-file %TEMP%\mc_ca1.env -p mc_ca1 up --build -d` (tras `down -v` del proyecto `mc_ca1`) | OK (2026-12-04, volúmenes nuevos) |
| 2 | `curl -fsS http://localhost:8090/health` (Etapa 1) | `{"status":"OK"}` |
| 3 | Carga inicial: `extraer --desde 2020-01-01T00:00:00Z` → `procesar` → `publicar` → `registrar`; luego `SHOW DATABASES` por Thrift incluye `analitica` | OK (30 citas seed → `analitica`) |
| 4 | Disparar `etl_medicitas` y comprobar `ultima_carga` con el lote real; dashboard `indicadores` responde 200 | OK (`ultima_carga` con lote DAG; API dashboard 200) |
| 5 | `docker compose -p mc_ca1 restart spark-thrift hive-metastore superset` | OK |
| 6 | Tras reinicio: `analitica` en metastore + health + dashboard 200 | OK (`analitica` + health 200 + dashboard API 200; `ultima_carga` intacta) |

**Firmado:** Matías · **2026-12-04** (repetición con volúmenes vacíos tras la revisión crítica) ·
env temporal `%TEMP%\mc_ca1.env` (puertos 8090/6777/8089/10001/5440/6380/8082;
`PERMITIR_CLAVES_EJEMPLO=1`); volúmenes `mc_ca1_*`; sin `down -v` sobre
`medicitas_*`. En Windows hay que exportar las variables del env a la sesión
(o fijar `POSTGRES_PORT` etc.) para que Compose no tome el `.env` del repo
principal al interpolar puertos.

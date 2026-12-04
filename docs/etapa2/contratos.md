# Contratos del pipeline (etapa E0)

Interfaces congeladas entre frentes de la Etapa 2. **Cambiar un contrato exige
acuerdo de los tres** y un commit que actualice este archivo y el código en el
mismo movimiento. Plan y dueños: [`plan-trabajo.md`](plan-trabajo.md).
El porqué de cada elección y sus trade-offs: [`decisiones.md`](decisiones.md).

| ID | Contrato | Dueño | Estado |
|----|----------|-------|--------|
| E0-1 | Esquema de extracción | Elías | **cerrado** |
| E0-2 | Lote crudo y manifiesto | Elías | **cerrado** |
| E0-3 | Estrella, catálogo y particiones | Cristian | **cerrado** (diseño + DDL CR-8 en `etapa2/ddl/`) |
| E0-4 | CLI y línea de contadores | Cristian | **cerrado** (extracción, transformación y publicación) |
| E0-5 | Servicios, volúmenes y variables `ETL_*` | Matías | **cerrado (mínimo propio)**; se sustituye al llegar el Compose del docente |
| E0-6 | Rol SQL `medicitas_etl` | Elías | **cerrado** |

## E0-1 · Esquema de extracción

Fuente única: `etapa2/jobs/comun/esquema.py`. El `SELECT` se genera desde esa
lista; nunca `SELECT *`. Lo que no está en la lista no sale del OLTP.

| Lote | Columnas (destino) | Origen |
|------|--------------------|--------|
| `citas` (incremental) | `cita_id`, `clinica_id`, `profesional_id`, `servicio_id`, `creado_en`, `inicio`, `fin`, `estado`, `cita_origen_id`, `version`, `actualizado_en` | `"Cita"` |
| `profesionales` (snapshot) | `profesional_id`, `clinica_id`, `especialidad`, `activo`, `actualizado_en` | `"Profesional"` ⋈ `"Especialidad"` |
| `clinicas` (snapshot) | `clinica_id`, `identificador`, `nombre`, `zona_horaria` | `"Clinica"` |
| `servicios` (snapshot) | `servicio_id`, `clinica_id`, `nombre`, `duracion_minutos`, `especialidad` | `"Servicio"` ⋈ `"Especialidad"` |

Reglas:
- Tipos admitidos: `string`, `timestamp` (UTC), `bigint`, `boolean`.
- Prohibidas (E2-10): paciente, contacto, nota clínica, usuario, identificación,
  motivo de cancelación y quién canceló. `esquema.validar_todas()` falla si
  alguna se cuela.
- `version` la mantiene el motor (migración 08) y es la base del dedup de B.
- Los nombres son los de `etapa2/control/*.csv`: el lote real y el de control
  son intercambiables.

## E0-2 · Lote crudo y manifiesto

```
$ETL_RAW_DIR/lotes/<loteId>/            # loteId = 20261130T100003123456Z (corte UTC)
├── citas/part-00000-….parquet
├── profesionales/part-00000-….parquet
├── clinicas/part-00000-….parquet
├── servicios/part-00000-….parquet
└── _MANIFEST.json                      # último, escrito con rename atómico
```

```json
{
  "loteId": "20261130T100003123456Z",
  "esquema": 1,
  "corteDesde": {"actualizadoEn": "2026-11-29T23:00:00+00:00", "citaId": "c05…"},
  "corteHasta": {"actualizadoEn": "2026-11-30T10:00:03.123456+00:00", "citaId": "ffffffff-…"},
  "filas": {"citas": 27, "profesionales": 4, "clinicas": 3, "servicios": 6},
  "sha256": {"citas/part-00000-….parquet": "…"},
  "estado": "completo",
  "creadoEn": "2026-11-30T10:00:04+00:00"
}
```

**Lote listo** (lo que exige `manifiesto.verificar`): manifiesto presente y con
todos los campos, `estado == "completo"`, cada archivo del `sha256` existe y su
hash coincide. Cualquier otra cosa no existe para el pipeline y se conserva para
auditoría. `corteDesde` es `null` en la carga histórica.

## E0-3 · Estrella, catálogo y particiones

El diseño queda cerrado con los mismos objetos, grano, columnas y particiones de
`plan-trabajo.md` §2.3. CR-3 construye fecha, clínica y servicio como DataFrames;
CR-4 añade la historia de profesional y CR-5 integra el hecho con esas
dimensiones, sin cambiar las columnas ni las interfaces de este contrato. CR-6
ya materializa hechos nuevos y las cuatro dimensiones completas en el directorio
preparado descrito en [`warehouse.md`](pipeline/warehouse.md#cr-6--carga-histórica-e-incremental).
CR-7 publica esa estrella en Parquet por partición y CR-8 agrega el DDL en
`etapa2/ddl/` con registro idempotente de particiones; el Metastore compartido y
Superset siguen a cargo de MA-1/MA-2.

| Objeto Hive | Grano | Columnas | Partición |
|---|---|---|---|
| `analitica.hecho_cita` | una fila por cita | `cita_sk`, `cita_id`, `clinica_id`, `clinica_sk`, `profesional_sk`, `servicio_sk`, `fecha_creacion_sk`, `fecha_atencion_sk`, `cita_origen_id`, `estado`, `version_aplicada`, `creado_en`, `inicio`, `fin`, `duracion_minutos`, `horas_anticipacion` | `anio/mes` enteros de `inicio` en `America/Costa_Rica` |
| `analitica.dim_fecha` | un día | `fecha_sk`, `fecha`, `anio`, `mes`, `trimestre`, `dia_semana`, `es_fin_semana` | — |
| `analitica.dim_clinica` | una clínica | `clinica_sk`, `clinica_id`, `identificador`, `nombre` | — |
| `analitica.dim_servicio` | un servicio | `servicio_sk`, `servicio_id`, `clinica_id`, `nombre`, `duracion_minutos`, `especialidad` | — |
| `analitica.dim_profesional` | una versión de profesional | `profesional_sk`, `profesional_id`, `clinica_id`, `especialidad`, `vigente_desde`, `vigente_hasta`, `es_actual` | — |
| `analitica.ultima_carga` | última publicación | `lote_id`, `completado_en`, `leidas`, `validas`, `rechazadas`, `aplicadas` | — |
| `analitica.estado_publicacion` | barrera de publicación | `estado`, `publicacion_id`, `generacion`, `actualizado_en` | — |

### Bloqueo de consultas y catálogo (contrato CR ↔ MA)

- CR-7 crea `$ETL_ESTADO_DIR/publicacion.pendiente.json` antes de mutar el
  warehouse y lo retira al completar la publicación física. Los lectores de jobs
  deben entrar por `spark.sesion_desde_warehouse`: si el aviso existe, fallan sin
  servir datos. `--dry-run` no crea el aviso ni cambia archivos.
- Spark Thrift y Superset no leen el archivo, pero sí la tabla
  `analitica.estado_publicacion`: CR-7 la escribe en `pendiente` antes de tocar
  dimensiones/particiones y en `completo` al terminar. Los cinco datasets
  virtuales del tablero (`ind_*`) solo devuelven filas si `ep.estado='completo'`;
  una publicación interrumpida los deja vacíos en vez de servir mezclas.
  Las tablas físicas siguen expuestas al admin de Superset/SQL Lab, que es una
  consola de evaluador, no una ruta de clínica.
- La secuencia de integración es: `publicar --lote` → `jobs.catalogo.registrar`
  (o `--particiones`) → comprobar salida `0`. El estado `pendiente` cubre el
  intervalo entre CR-7 y el registro; `registrar` corrige una `LOCATION` previa
  (I-02) y es idempotente.
- Si publicación o catálogo fallan, las consultas virtuales quedan bloqueadas.
  Se reintenta el mismo lote y luego el registro; un lote ya aplicado no vuelve a
  escribir datos ni cambia `ultima_carga`, y el registro `SYNC`/`ADD`/`DROP` es
  idempotente.
- Superset consulta únicamente `analitica.*` mediante Spark Thrift con el mismo
  metastore y volumen. El metastore guarda esquema, ubicaciones y particiones;
  nunca sustituye los Parquet ni se consulta el OLTP como warehouse.

### Claves sustitutas y roles de fecha

Las claves de cita, clínica y servicio son cadenas de 16 hex calculadas con Spark,
sin depender del orden del lote ni de una secuencia física:

```sql
substr(sha2(concat(clinica_id,'|',entidad_id),256),1,16)
```

`entidad_id` es `cita_id`, `servicio_id` o `clinica_id`, respectivamente; en
`dim_clinica`, por tanto, la fórmula concatena dos veces `clinica_id`. Esta es la
misma fórmula que usan CR-3 y el conjunto de control para esas entidades.

`fecha_sk` es un entero `YYYYMMDD` del día en `America/Costa_Rica`; `fecha` es
`date`, y `anio`, `mes`, `trimestre` y `dia_semana` son enteros. El día de semana
es ISO (lunes=1, domingo=7) y `es_fin_semana` es booleano. `dim_fecha` cubre todos
los días desde 2024-01-01 hasta 2027-12-31, ambos inclusive (1461 filas), aunque
no haya hechos en esas fechas. `fecha_creacion_sk` y `fecha_atencion_sk` son dos
roles de esta misma dimensión, calculados respectivamente desde `creado_en` e
`inicio` convertidos a `America/Costa_Rica`.

### Profesional SCD2

`profesional_sk` identifica **una versión**, no solo al profesional, para que los
joins existentes del hecho por `profesional_sk` no multipliquen filas:

```sql
substr(sha2(concat(clinica_id,'|',profesional_id,'|',unix_micros(vigente_desde)),256),1,16)
```

Spark calcula `unix_micros(vigente_desde)` sobre el timestamp UTC; el número no
depende de la zona horaria de la sesión. Las vigencias son intervalos
`[vigente_desde, vigente_hasta)`, sin solape; la versión actual tiene
`vigente_hasta = NULL` y `es_actual = true`. El hecho de CR-5 apunta a la versión
cuyo intervalo contiene `creado_en`, no necesariamente a la actual.

La historia real está implementada en `jobs/transformacion/scd2.py` (CR-4):
reconoce la primera foto con `row_number`, detecta cambios con `lag`, cierra
vigencias con `lead` y asocia citas por `creado_en`; su contrato y límites se
detallan en [`scd2.md`](pipeline/scd2.md). `jobs/transformacion/particiones.py` (CR-5) ya
integra esa asociación en el hecho DataFrame. El fixture de
`jobs/indicadores/fixture.py` (solo pruebas) sigue siendo deliberadamente una
foto tipo 1 para conciliar indicadores: no evidencia SCD2 ni implementa la clave
por versión.

Estado operativo (no expuesto a Superset), en `$ETL_WAREHOUSE_DIR/_estado/`:
`punto_control.json`, `lotes_aplicados.jsonl`, `publicacion.jsonl`,
`cuarentena/<loteId>.parquet`, `preparados/<loteId>/`,
`historial_profesionales/` y `generacion.json`. CR-6 escribe cuarentena,
preparados e historia privada; CR-7 escribe `publicacion.jsonl`,
`publicacion.pendiente.json`, `lotes_aplicados.jsonl`, `generacion.json` y el
staging en `<warehouse>/_publicacion/`.

## E0-4 · CLI y línea de resultado

```bash
python -m jobs.extraccion.extraer    --lote <id|auto> --desde <iso>
python -m jobs.transformacion.procesar --lote <id>
python -m jobs.publicacion.publicar    --lote <id> [--dry-run]
python -m jobs.catalogo.registrar      [--particiones 2026-10,2026-11]
python -m jobs.indicadores.verificar   --esperado control/esperado.json  # C (cwd etapa2/)
```

Una sola línea JSON en stdout; el diagnóstico va a stderr:

```json
{"unidad": "extraccion", "lote": "…", "leidas": 27, "validas": 27,
 "rechazadas": 0, "aplicadas": 0, "particiones": 0, "estado": "ok", "detalle": ""}
```

Códigos: `0` ok · `2` rechazo de validación (nada aplicado) · `3` infraestructura.
Nunca `0` con el trabajo a medias. Implementación: `jobs/comun/salida.py`.

## E0-6 · Rol `medicitas_etl`

`db/migrations/09_rol_etl.sql` y `db/migrations/10_rol_etl_candado.sql`.

- `NOLOGIN` en la migración; la contraseña la fija el arranque desde
  `ETL_DB_PASSWORD` (nada de secretos en el repositorio).
- `SELECT` solo en `"Cita"`, `"Clinica"`, `"Profesional"`, `"Servicio"`,
  `"Especialidad"`.
- `GRANT MAINTAIN` solo sobre `"Cita"`: en PostgreSQL 18 es el privilegio
  mínimo de `LOCK TABLE "Cita" IN SHARE MODE` (candado del corte E2-2;
  `MAINTAIN`, `UPDATE`, `DELETE` o `TRUNCATE`). No deja leer ni modificar
  filas. `REFERENCES` no habilita ese candado. `INSERT`, `UPDATE` y `DELETE`
  siguen denegados.
- `BYPASSRLS` a propósito: el extractor ve todas las clínicas. El aislamiento
  entre clínicas se impone en la consulta analítica (E2-10), no en la extracción.
- Variable de conexión: `ETL_DB_DSN=postgres://medicitas_etl:<clave>@db:5432/medicitas`.

## E0-5 · Infraestructura (mínimo propio)

Hasta que llegue el Compose del docente, MediCitas usa este mínimo en el
mismo [`docker-compose.yml`](../../docker-compose.yml). `metastore-db` y
`hive-metastore` están **implementados mínimo propio** (E2-11): Postgres solo
de metadatos, Thrift 9083 sin puerto de host, `hive.metastore.warehouse.dir=/data/warehouse`.
El metastore monta `mc_warehouse` en esa ruta: Hive 3 comprueba el `LOCATION` en
su propio proceso. `spark-thrift` está
**implementado mínimo propio** (E2-7): HiveServer2 de la imagen `spark`
(PySpark 3.5.10), puerto de host `127.0.0.1:${THRIFT_PORT:-10000}`,
`hive.metastore.uris=thrift://hive-metastore:9083` y
`spark.sql.warehouse.dir=/data/warehouse`. Superset está **implementado**
(MA-2): imagen `apache/superset:4.1.4`, volumen `mc_superset`, bootstrap al
arrancar y conexión `analitica` hacia Thrift (no hacia el OLTP). Airflow está
en el mínimo de SequentialExecutor y SQLite local (`mc_airflow`) y arranca con
`docker compose up` (sin perfil). El job `spark` sigue en el perfil `etl`.
El resto se reemplaza con el stack oficial cuando llegue.

| Pieza | Valor |
|-------|--------|
| Volúmenes | `mc_raw` → `/data/raw`, `mc_warehouse` → `/data/warehouse`, `mc_airflow` → `/data/airflow`, `mc_metastore` (datos de `metastore-db`), `mc_superset` → `/data/superset` |
| Rutas | `ETL_RAW_DIR`, `ETL_WAREHOUSE_DIR`, `ETL_ESTADO_DIR` (ver `jobs/comun/volumenes.py`) |
| Rol ETL | `etl-init` hace `ALTER ROLE medicitas_etl WITH LOGIN PASSWORD …` desde `ETL_DB_PASSWORD` |
| Jobs/pruebas | servicio `spark` (perfil `etl`): JDK 17 + Python 3.11 + PySpark 3.5.10 + JDBC |
| DSN | `ETL_DB_DSN=postgres://medicitas_etl:<clave>@db:5432/<POSTGRES_DB>` |
| Scripts | `etapa2-up` / `etapa2-test` (`.sh` en Bash; `.ps1` en PowerShell) |

Variables en `.env.example`. Ya tienen servicio: `METASTORE_DB_USER` (def.
`hive`), `METASTORE_DB_NAME` (def. `metastore`), `METASTORE_DB_PASSWORD` y las
de Airflow, `THRIFT_PORT` (def. 10000, solo loopback), `SUPERSET_PORT` (def.
8088), `SUPERSET_SECRET_KEY`, `SUPERSET_ADMIN_USERNAME` / `PASSWORD` / `EMAIL` y
`SUPERSET_CLINICA_{NORTE,SUR,ESTE}_USERNAME` / `PASSWORD` (cuentas locales de
Superset; ver `docs/etapa2/superset/seguridad.md`).

### Esqueleto completo (pendiente del Compose del docente)

Los **nombres de servicio**, **puertos de host** (variables en `.env.example`) y
**volúmenes** siguientes son el contrato E0-5 para MA-1 y el stack completo de
Etapa 2. `metastore-db` y `hive-metastore` están **implementados mínimo propio**
(`apache/hive:3.1.3`, esquema idempotente con `schematool -info` o
`-initSchema`). `spark-thrift` está **implementado mínimo propio** (misma
imagen que `spark`; `start-thriftserver.sh` propio porque el wheel no lo trae).
`superset` está **implementado** (`apache/superset:4.1.4`, bootstrap real).
`airflow` está **implementado mínimo (SequentialExecutor + SQLite local)** y
sin perfil `etl`. Cuando
llegue el Compose del docente se pueden ajustar versiones,
imágenes y healthchecks, **no** los nombres de servicio, ni los valores
contractuales de `${THRIFT_PORT}`, `${SUPERSET_PORT}` y `${AIRFLOW_PORT}`, ni las
rutas de montaje `/data/raw` y `/data/warehouse` (alineadas con
`jobs/comun/volumenes.py`).

| Servicio (nombre fijo) | Rol | Puerto host | Volúmenes / montajes |
|------------------------|-----|-------------|----------------------|
| `metastore-db` | Postgres solo metadatos Hive. **Implementado mínimo propio** | — (red interna) | `mc_metastore` |
| `hive-metastore` | Thrift API del metastore Hive (9083). **Implementado mínimo propio** | — (red interna) | usa `metastore-db`; credencial `METASTORE_DB_PASSWORD`; `mc_warehouse` → `/data/warehouse` (Hive 3 valida el `LOCATION` ahí) |
| `spark-thrift` | HiveServer2 sobre Spark (SQL analítico). **Implementado mínimo propio** | `127.0.0.1:${THRIFT_PORT}` (def. 10000) | `mc_raw` → `/data/raw`, `mc_warehouse` → `/data/warehouse` (igual que jobs); metastore `thrift://hive-metastore:9083`; warehouse `/data/warehouse` |
| `superset` | Tableros Superset. **Implementado** (4.1.4). Solo Thrift, no el OLTP | `${SUPERSET_PORT}` (def. 8088) | `mc_superset` → `/data/superset`; `SUPERSET_SECRET_KEY`; conexión `hive://hive@spark-thrift:10000/analitica` |
| `airflow` | Orquestación de DAGs. **Implementado mínimo (SequentialExecutor + SQLite local)** | `${AIRFLOW_PORT}` (def. **8081**; ≠ `API_PORT` 8080) | `mc_airflow` → `/data/airflow`; DAGs en `/opt/etapa2/airflow/dags`; comparte `mc_raw` y `mc_warehouse` |

El servicio de trabajo `spark` (mínimo actual) y los jobs PySpark no cambian de
ruta: leen `ETL_RAW_DIR` / `ETL_WAREHOUSE_DIR`. `spark-thrift` y `airflow` montan
los mismos volúmenes nombrados en esas rutas cuando existan en Compose.

## Pendientes que bloquean

| Contrato | Qué falta | Dueño |
|----------|-----------|-------|
| — | Ninguno de código: DDL, transformación, publicación, catálogo y corrida integrada del DAG están cerrados. Queda la evidencia externa (video, tag, instalación limpia) | Matías |

Confirmado en código (E0-4): `publicar --dry-run` valida el preparado (hechos,
dimensiones, referencias, publicación pendiente) y devuelve `aplicadas=0` sin
tocar el warehouse; la tarea `validar` del DAG usa esa semántica.

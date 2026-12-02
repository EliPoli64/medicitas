# Contratos del pipeline (etapa E0)

Interfaces congeladas entre frentes de la Etapa 2. **Cambiar un contrato exige
acuerdo de los tres** y un commit que actualice este archivo y el código en el
mismo movimiento. Plan y dueños: [`plan-trabajo.md`](plan-trabajo.md).

| ID | Contrato | Dueño | Estado |
|----|----------|-------|--------|
| E0-1 | Esquema de extracción | Elías | **cerrado** |
| E0-2 | Lote crudo y manifiesto | Elías | **cerrado** |
| E0-3 | Estrella, catálogo y particiones | Cristian | propuesto (borrador en `plan-trabajo.md` §2.3) |
| E0-4 | CLI y línea de contadores | Cristian | **cerrado para extracción** (transformación/publicación pendientes) |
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

## E0-4 · CLI y línea de resultado

```bash
python -m jobs.extraccion.extraer    --lote <id|auto> --desde <iso>
python -m jobs.transformacion.procesar --lote <id>          # pendiente (B)
python -m jobs.publicacion.publicar    --lote <id> [--dry-run]  # pendiente (B)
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
Superset; ver `docs/etapa2/seguridad.md`).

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
| E0-3 | Cerrar nombres, columnas y partición de la estrella | Cristian |
| E0-4 | CLI de transformación y publicación | Cristian |

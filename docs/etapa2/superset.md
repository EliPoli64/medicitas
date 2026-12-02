# Superset — MediCitas Etapa 2

## Cuatro indicadores (E2-9)

Los gráficos del dashboard consumen las mismas consultas Spark SQL que viven en
`etapa2/jobs/indicadores/consultas/`. Todos se filtran por **clínica** y **mes
de la atención programada** (`inicio` en zona `America/Costa_Rica`), con
desglose opcional por **profesional** y **servicio**.

### a) Conteo por estado

Cuenta citas en el periodo según su **último estado confirmado** en el warehouse.
`reprogramada` aparece como estado propio (la cita original), distinto de
`cancelada`. Sirve para ver volumen y mezcla de estados; no mide tasas.

**Limitaciones:** no distingue citas sucesoras de una reprogramación (tienen otro
`cita_id`); dos filas en el mismo mes pueden corresponder a la misma historia
clínica si hubo reprogramación.

### b) Tasa de ausentismo

**Fórmula:** `ausentes / (atendidas + ausentes)`.

Solo entran citas que efectivamente podían asistir o faltar (`atendida`,
`ausente`). Si no hay ninguna, el indicador es **sin dato** (`NULL`), no cero.

**Limitaciones:** no incluye reservas futuras ni canceladas; no normaliza por
capacidad de agenda.

### c) Tasa de cancelación

**Fórmula:** `canceladas / (reservadas + atendidas + ausentes + canceladas)`.

Las citas en estado `reprogramada` **quedan fuera** del numerador y del
denominador. Con denominador cero, resultado **sin dato**.

**Limitaciones:** una reprogramación no cuenta como cancelación; el denominador
excluye reprogramadas a propósito para no mezclar conceptos.

### d) Anticipación media (horas)

**Fórmula:** promedio de `(inicio − creado_en)` en horas, solo sobre citas cuyo
estado no es `reprogramada`. Las citas nuevas originadas por reprogramación usan
su propio `creado_en`.

**Limitaciones:** promedio simple (no ponderado por servicio ni duración); citas
reprogramadas originales no aportan al promedio.

### Conciliación

El job `python -m jobs.indicadores.verificar` (desde `etapa2/`) compara estos
resultados con `control/esperado.json`, incluyendo periodos vacíos
(`clinica-sur` 2026-11) y periodos solo con reprogramada (`clinica-este`
2026-10), donde las tasas deben ser `NULL` y nunca `0` engañoso.

## Arranque (MA-2)

Servicio `superset` en [`docker-compose.yml`](../../docker-compose.yml). Imagen
`apache/superset:4.1.4` definida en
[`etapa2/superset/Dockerfile`](../../etapa2/superset/Dockerfile), con PyHive 0.7.0
y SASL puro (`pure-sasl`, sin compilar libsasl2). Puerto de host
`${SUPERSET_PORT:-8088}` hacia el 8088 del contenedor. Los metadatos van a
SQLite en el volumen `mc_superset`, montado en `/data/superset`
(`SQLALCHEMY_DATABASE_URI` en
[`superset_config.py`](../../etapa2/superset/superset_config.py)). `SECRET_KEY`
sale de `SUPERSET_SECRET_KEY`. No hay secretos en el repositorio.

Superset no abre el OLTP. La única conexión analítica es Hive contra
`spark-thrift`.

Al arrancar, el CMD de la imagen ejecuta
[`bootstrap.sh`](../../etapa2/superset/bootstrap.sh) y después el gunicorn de
la imagen. Reiniciar el contenedor vuelve a correr el bootstrap.

### Pasos

1. `superset db upgrade` — esquema de metadatos al día.
2. `superset fab create-admin` — usuario desde entorno (`SUPERSET_ADMIN_USERNAME`,
   `SUPERSET_ADMIN_PASSWORD`; defectos `admin`/`admin` solo en local). Si el
   usuario ya existe, el script **sigue** (idempotente).
3. `superset init` — roles y permisos por defecto de FAB.
4. [`crear_conexion.py`](../../etapa2/superset/crear_conexion.py) — stub de base
   Hive `analitica` en `/tmp/analitica` solo para que PyHive pueda hacer `USE`
   en el primer arranque. Tras `etapa2-up`, `publicar_fixture` **recrea**
   `analitica` con `LOCATION` en `/data/warehouse/analitica` y las tablas E0-3.
   Conexión Superset `analitica`: `hive://hive@spark-thrift:10000/analitica`.
5. Por cada `*.zip` en [`etapa2/superset/assets/`](../../etapa2/superset/assets/):
   `superset import-dashboards -p <zip>`, o `superset import-directory` tras
   descomprimir si el export no admite import directo. Sin `.zip`, avisa y termina
   con código 0 (assets pendientes de MA-5).

### Idempotencia

Reiniciar el contenedor y volver a ejecutar el bootstrap es seguro: `db upgrade`
y `init` son idempotentes; `create-admin` tolera admin existente; la conexión
`analitica` se busca por nombre; la importación de assets puede repetirse
(convención: un zip versionado por entrega de MA-5).

### Variables (defectos locales, sin secretos en repo)

| Variable | Defecto | Uso |
|----------|---------|-----|
| `SUPERSET_PORT` | `8088` | Puerto de host |
| `SUPERSET_SECRET_KEY` | `cambiar_en_local` | `SECRET_KEY` del proceso |
| `SUPERSET_ADMIN_USERNAME` | `admin` | Cuenta inicial |
| `SUPERSET_ADMIN_PASSWORD` | `admin` | Solo desarrollo local |
| `SUPERSET_ADMIN_EMAIL` | `admin@localhost` | Email del admin |
| `SUPERSET_ASSETS_DIR` | `etapa2/superset/assets` | Carpeta de zips |

Roles y RLS por clínica (MA-7): [`etapa2/superset/rls/`](../../etapa2/superset/rls/).
Datasets y gráficos (MA-5) siguen pendientes.

## Reemplazo por la publicación real (Cristian)

Cuando exista `jobs.publicacion.publicar` en el DAG:

1. Parar consultas: `docker compose stop superset spark-thrift` (o `pause` del DAG).
2. En Metastore / Thrift: `DROP DATABASE IF EXISTS analitica CASCADE` (solo el
   fixture; no tocar `probe_e2_7` ni otras bases de prueba).
3. En el volumen `mc_warehouse`, borrar **solo** `/data/warehouse/analitica`
   generado por `publicar_fixture` (no `_estado/` ni lotes en `/data/raw`).
4. Ejecutar el DAG (tarea `publicar`) o el CLI real con el lote correspondiente;
   debe recrear las mismas tablas `analitica.*` sobre el warehouse.
5. Reimportar assets MA-5 (mismos `.zip` en `etapa2/superset/assets/`).
6. `./scripts/etapa2-test.sh` (o `.ps1`): pruebas U5/U6 y conciliación E2-9 en verde.
7. `docker compose up -d superset spark-thrift`.

Hasta entonces, `python -m jobs.indicadores.publicar_fixture` es el sustituto
acordado (lote `fixture-control`, contadores alineados con `control/esperado.json`).
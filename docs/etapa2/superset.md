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
5. [`crear_dashboard.py`](../../etapa2/superset/crear_dashboard.py) — datasets,
   cuatro gráficos, tarjeta de última carga y dashboard `indicadores`. Idempotente.
   Corre dentro del proceso (el gunicorn todavía no escucha), no por API REST.
6. Por cada `*.zip` opcional en [`etapa2/superset/assets/`](../../etapa2/superset/assets/):
   `superset import-dashboards -p <zip>`, o `superset import-directory` tras
   descomprimir. Sin `.zip` el paso se omite: el dashboard ya lo creó el script.
7. [`aplicar_rls.py`](../../etapa2/superset/aplicar_rls.py) — roles de clínica,
   usuarios locales y reglas RLS. Siempre, después del dashboard (y del zip si
   lo hubiera).

### Idempotencia

Reiniciar el contenedor y volver a ejecutar el bootstrap es seguro: `db upgrade`
y `init` son idempotentes; `create-admin` tolera admin existente; la conexión
`analitica` se busca por nombre; `crear_dashboard.py` actualiza datasets y
gráficos por nombre; `aplicar_rls.py` actualiza reglas y contraseñas locales.
Un `.zip` en `assets/` sigue siendo opcional.

### Variables (defectos locales, sin secretos en repo)

| Variable | Defecto | Uso |
|----------|---------|-----|
| `SUPERSET_PORT` | `8088` | Puerto de host |
| `SUPERSET_SECRET_KEY` | `cambiar_en_local` | `SECRET_KEY` del proceso |
| `SUPERSET_ADMIN_USERNAME` | `admin` | Cuenta inicial |
| `SUPERSET_ADMIN_PASSWORD` | `admin` | Solo desarrollo local |
| `SUPERSET_ADMIN_EMAIL` | `admin@localhost` | Email del admin |
| `SUPERSET_ASSETS_DIR` | `etapa2/superset/assets` | Carpeta de zips |

Roles y RLS por clínica (MA-7): [`aplicar_rls.py`](../../etapa2/superset/aplicar_rls.py)
y [`docs/etapa2/seguridad.md`](seguridad.md). El bootstrap lo aplica al final.

## Datasets y dashboard (MA-5)

Conexión única: `analitica` (`hive://hive@spark-thrift:10000/analitica`). Ningún
dataset apunta al OLTP.

| Dataset | Tipo | Para qué |
|---------|------|----------|
| `hecho_cita`, `dim_clinica`, `dim_servicio`, `dim_profesional` | Físico | Tabla Hive. Columna `clinica_id` (U6). |
| `dim_fecha` | Físico | Calendario compartido. **Sin** `clinica_id`: no llevará RLS de clínica. |
| `ultima_carga` | Físico | Fila global de la carga. **Sin** `clinica_id`. |
| `ind_conteo`, `ind_ausentismo`, `ind_cancelacion`, `ind_anticipacion` | Virtual | SQL de `consultas/{a,b,c,d}.sql` **sin** `WHERE` de clínica ni mes. Grano profesional/servicio. Exponen `clinica_id`, `anio`, `mes`. |
| `ind_ultima_carga` | Virtual | `ultima_carga` × `dim_clinica`, para que la tarjeta filtre por clínica y exponga `clinica_id`. |

El gráfico guardado re-agrega con la fórmula de la spec (no promedia tasas ni
promedios parciales):

- **b** `ausentes / (atendidas + ausentes)`, `NULL` si el denominador es 0.
- **c** `canceladas / (reservadas + atendidas + ausentes + canceladas)`, sin
  reprogramadas, `NULL` si el denominador es 0.
- **d** `SUM(horas) / n` sobre citas no reprogramadas, `NULL` si no hay citas.

Desglose: columnas `profesional_id` y `servicio_id` (el gráfico las agrupa).
La cifra de clínica/mes es la misma agregación que
`jobs.indicadores.verificar`. Filtros nativos del dashboard `indicadores`:
**Clínica**, **Año** y **Mes**. Año y mes no aplican a la tarjeta de última
carga (no tiene periodo).

`cache_timeout = -1` en datasets y gráficos. `DATA_CACHE_CONFIG` es
`NullCache`: cada consulta va a Hive. No hay resultado viejo que invalidar.
Tras publicar, el siguiente refresco del dashboard ve las tablas nuevas. Si
algún día se activa caché, hay que parar `superset` durante la publicación (el
runbook de abajo ya lo hace) y volver a levantarlo antes de consultar.

E2-10 deja la caché apagada a propósito. Superset no separa el resultado
cacheado por la regla RLS del usuario: un hit de admin (las tres clínicas)
podría servirse a `clinica_norte`. `test_E2_10_cache_no_entrega_datos_de_otra_clinica`
exige `cache_timeout = -1` en los gráficos y `is_cached` falso.

Inspección visual del tablero: no verificada en esta unidad (la conciliación
de clinica-norte 2026-10 va por la API en
`test_E2_9_dashboard_datos_concuerdan_con_esperado`).

## Reemplazo por la publicación real (Cristian)

Cuando exista `jobs.publicacion.publicar` en el DAG:

1. Parar consultas: `docker compose stop superset spark-thrift` (o `pause` del DAG).
2. En Metastore / Thrift: `DROP DATABASE IF EXISTS analitica CASCADE` (solo el
   fixture; no tocar `probe_e2_7` ni otras bases de prueba).
3. En el volumen `mc_warehouse`, borrar **solo** `/data/warehouse/analitica`
   generado por `publicar_fixture` (no `_estado/` ni lotes en `/data/raw`).
4. Ejecutar el DAG (tarea `publicar`) o el CLI real con el lote correspondiente;
   debe recrear las mismas tablas `analitica.*` sobre el warehouse.
5. `docker compose up -d superset spark-thrift`. El bootstrap es idempotente y
   los datasets apuntan a `analitica.*` por nombre (no hay zip que reimportar).
6. `./scripts/etapa2-test.sh` (o `.ps1`): pruebas U5/U6 y conciliación E2-9 en verde.

Hasta entonces, `python -m jobs.indicadores.publicar_fixture` es el sustituto
acordado (lote `fixture-control`, contadores alineados con `control/esperado.json`).
# Superset — MediCitas Etapa 2

## Cuatro indicadores (E2-9)

Los gráficos del dashboard reutilizan la **misma fórmula** que las consultas
Spark SQL de `etapa2/jobs/indicadores/consultas/`, pero Superset guarda una
copia embebida en `crear_dashboard.py` (`VIRTUALES`). No hay generación
automática: `test_indicadores.py` valida las fórmulas del CLI y
`test_superset_dashboard.py` los valores del tablero; si una cambia, hay que
actualizar la otra. Todos se filtran por **clínica** y **mes de la atención
programada** (`inicio` en zona `America/Costa_Rica`), con desglose opcional por
**profesional** y **servicio**.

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

Servicio `superset` en [`docker-compose.yml`](../../../docker-compose.yml). Imagen
`apache/superset:4.1.4` definida en
[`etapa2/superset/Dockerfile`](../../../etapa2/superset/Dockerfile), con PyHive 0.7.0
y SASL puro (`pure-sasl`, sin compilar libsasl2). Puerto de host
`${SUPERSET_PORT:-8088}` hacia el 8088 del contenedor. Los metadatos van a
SQLite en el volumen `mc_superset`, montado en `/data/superset`
(`SQLALCHEMY_DATABASE_URI` en
[`superset_config.py`](../../../etapa2/superset/superset_config.py)). `SECRET_KEY`
sale de `SUPERSET_SECRET_KEY`. No hay secretos en el repositorio.

Superset no abre el OLTP. La única conexión analítica es Hive contra
`spark-thrift`.

Al arrancar, el CMD de la imagen ejecuta
[`bootstrap.sh`](../../../etapa2/superset/bootstrap.sh) y después el gunicorn de
la imagen. Reiniciar el contenedor vuelve a correr el bootstrap.

### Pasos

1. `superset db upgrade` — esquema de metadatos al día.
2. `superset fab create-admin` — usuario desde entorno (`SUPERSET_ADMIN_USERNAME`,
   `SUPERSET_ADMIN_PASSWORD`; defectos `admin`/`admin` solo en local). Si el
   usuario ya existe, el script **sigue** (idempotente).
3. `superset init` — roles y permisos por defecto de FAB.
4. [`crear_conexion.py`](../../../etapa2/superset/crear_conexion.py) — conexión
   Superset `analitica`: `hive://hive@spark-thrift:10000/analitica`. El catálogo
   lo crea el pipeline real (`publicar` + `registrar`); el arranque no publica
   fixtures (decisión D2).
5. [`crear_dashboard.py`](../../../etapa2/superset/crear_dashboard.py) — datasets,
   cuatro gráficos, tarjeta de última carga y dashboard `indicadores`. Idempotente.
   Corre dentro del proceso (el gunicorn todavía no escucha), no por API REST.
6. Por cada `*.zip` opcional en [`etapa2/superset/assets/`](../../../etapa2/superset/assets):
   `superset import-dashboards -p <zip>`, o `superset import-directory` tras
   descomprimir. Sin `.zip` el paso se omite: el dashboard ya lo creó el script.
7. [`aplicar_rls.py`](../../../etapa2/superset/aplicar_rls.py) — roles de clínica,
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

Roles y RLS por clínica (MA-7): [`aplicar_rls.py`](../../../etapa2/superset/aplicar_rls.py)
y [`docs/etapa2/superset/seguridad.md`](seguridad.md). El bootstrap lo aplica al final.

## Datasets y dashboard (MA-5)

Conexión única: `analitica` (`hive://hive@spark-thrift:10000/analitica`). Ningún
dataset apunta al OLTP.

| Dataset | Tipo | Para qué |
|---------|------|----------|
| `hecho_cita`, `dim_clinica`, `dim_servicio`, `dim_profesional` | Físico | Tabla Hive. Columna `clinica_id` (U6). |
| `dim_fecha` | Físico | Calendario compartido. **Sin** `clinica_id`: no llevará RLS de clínica. |
| `ultima_carga` | Físico | Fila global de la carga. **Sin** `clinica_id`. |
| `estado_publicacion` | Físico | Barrera `pendiente/completo`; los virtuales la exigen, no se expone como dataset. |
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

## Reemplazo por la publicación real — hecho (I-2/I-3, 2026-12-03)

La fixture ya no alimenta Superset. El procedimiento ejecutado fue el
documentado: DROP de las tablas fixture en el Metastore, warehouse a cero
(control y OLTP son universos incompatibles en un mismo warehouse), lotes del
control por el pipeline real (`procesar → publicar → registrar`), y las mismas
pruebas de dashboard y aislamiento en verde **sin tocar datasets ni gráficos**:
los datasets se atan al nombre `analitica.*`, no a la ubicación física
(decisión D8 del plan de integración). La conciliación de clinica-norte
2026-10 es contra hechos cuyo `ultima_carga.lote_id` es `incremental` (lote del
pipeline), no `fixture-control`.

`publicar_fixture` queda solo como objeto de su propia prueba
(`test_E2_7_fixture_en_metastore_en_sesion_nueva`); exige `E2_SOLO_PRUEBAS=1`
o `E2_INFRA=1`, y no forma parte de `etapa2-up` ni de los comandos operativos.
`etapa2-test` publica el control por el pipeline real en su etapa de setup.
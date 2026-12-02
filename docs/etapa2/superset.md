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

Script: [`etapa2/superset/bootstrap.sh`](../../etapa2/superset/bootstrap.sh).
Se ejecuta **dentro del contenedor** del servicio `superset` cuando E0-5 esté
cableado en Compose (hoy el servicio aún no está implementado).

### Pasos

1. `superset db upgrade` — esquema de metadatos al día.
2. `superset fab create-admin` — usuario desde entorno (`SUPERSET_ADMIN_USERNAME`,
   `SUPERSET_ADMIN_PASSWORD`; defectos `admin`/`admin` solo en local). Si el
   usuario ya existe, el script **sigue** (idempotente).
3. `superset init` — roles y permisos por defecto de FAB.
4. Por cada `*.zip` en [`etapa2/superset/assets/`](../../etapa2/superset/assets/):
   `superset import-dashboards -p <zip>`, o `superset import-directory` tras
   descomprimir si el export no admite import directo. Sin `.zip`, avisa y termina
   con código 0 (assets pendientes de MA-5).

### Idempotencia

Reiniciar el contenedor y volver a ejecutar el bootstrap es seguro: `db upgrade`
y `init` son idempotentes; `create-admin` tolera admin existente; la importación
de assets puede repetirse (convención: un zip versionado por entrega de MA-5).

### Variables (defectos locales, sin secretos en repo)

| Variable | Defecto | Uso |
|----------|---------|-----|
| `SUPERSET_ADMIN_USERNAME` | `admin` | Cuenta inicial |
| `SUPERSET_ADMIN_PASSWORD` | `admin` | Solo desarrollo local |
| `SUPERSET_ADMIN_EMAIL` | `admin@localhost` | Email del admin |
| `SUPERSET_ASSETS_DIR` | `etapa2/superset/assets` | Carpeta de zips |

Roles y RLS por clínica (MA-7): [`etapa2/superset/rls/`](../../etapa2/superset/rls/).

### Qué falta para ejecutarlo de verdad

- Servicio `superset` en `docker-compose.yml` (contrato E0-5): imagen, volumen
  `mc_superset`, `SUPERSET_SECRET_KEY`, puerto `${SUPERSET_PORT}`.
- Conexión Hive/Thrift al warehouse y datasets publicados (frente B + MA-5).

Hasta entonces, el esqueleto documenta el flujo; la verificación local del
script es solo sintaxis (`bash -n`), no una corrida contra Superset.
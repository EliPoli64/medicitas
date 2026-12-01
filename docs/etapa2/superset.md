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
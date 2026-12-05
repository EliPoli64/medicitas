# Conjunto de control (Etapa 2)

Datos sintéticos, fijos y pequeños para verificar el pipeline a mano. Lo usan
las tres personas del grupo: nadie valida con datos distintos. Sin pacientes,
notas ni contactos (E2-10).

| Archivo | Contenido |
|---------|-----------|
| `citas_lote1.csv` | Carga histórica: 11 filas |
| `citas_lote2.csv` | Incremental: 16 filas (cambios, duplicado, versión atrasada, 4 inválidas) |
| `profesionales_lote1.csv`, `_lote2.csv` | Foto de la dimensión por lote, para detectar el cambio de especialidad (SCD2) |
| `esperado.json` | Resultado correcto, calculado **a mano** (no por código) |

## Qué casos contiene

- 3 clínicas, 4 profesionales con 4 especialidades, periodos 2026-10 y 2026-11
  (mes de la atención programada, hora de Costa Rica).
- Los 5 estados. `c04` pasa a `reprogramada` y nace `c05` con `cita_origen_id=c04`
  (otra identidad, creada con su propio `creado_en`). Igual `c12` → `c13`.
- Duplicado exacto: `c01` v2 dos veces en el lote 2.
- Versión atrasada: `c07` llega como v2 `atendida` en el lote 1 y como v1
  `reservada` en el lote 2; no debe revertirse.
- Inválidas: `c90` estado desconocido, `c91` sin clínica, `c92` sin `inicio`,
  `c93` profesional inexistente.
- Profesional `p2` cambia de `medicina-general` a `cardiologia` el 2026-10-05
  12:00. `c03` y `c04` se crearon antes; `c05`, después. El cambio llega dos
  veces en el lote 2 y debe producir una sola versión.

## Cómo se calcularon los esperados

`norte 2026-10` (c01 atendida, c02 ausente, c03 cancelada, c04 reprogramada, c05 reservada):

- ausentismo = 1 / (1 atendida + 1 ausente) = 0.5
- cancelación = 1 / (1 + 1 + 1 + 1) = 0.25 (la reprogramada no cuenta)
- anticipación (sin c04): c01 96 h, c02 96 h, c03 168 h, c05 336 h → 696 / 4 = 174 h

`norte 2026-11` (c06 reservada, c07 atendida): ausentismo 0/1 = 0; cancelación
0/2 = 0; anticipación (120 h + 48 h) / 2 = 84 h.

`sur 2026-10` (c08 atendida, c09 ausente, c10 reservada): ausentismo 0.5;
cancelación 0/3 = 0; anticipación (24 + 24 + 72) / 3 = 40 h.

`este 2026-10` (solo c12 reprogramada): los tres indicadores son **sin dato**,
no 0 (denominadores en cero; sin citas no reprogramadas).

`este 2026-11` (c11 cancelada, c13 reservada): ausentismo sin dato;
cancelación 1/2 = 0.5; anticipación (96 + 936) / 2 = 516 h.

`sur 2026-11` no tiene citas: periodo vacío, todo sin dato.

Contadores de lotes: 27 leídas (11 + 16); 4 rechazadas; 1 duplicado exacto;
1 obsoleta (`c07` v1); 23 válidas (27 − 4); 13 hechos (una fila por cita).

Las pruebas (`etapa2/tests/`) comprueban que estos datos y los esperados son
coherentes entre sí. Cuando exista el pipeline, sus resultados se comparan con
`esperado.json`, nunca con un cálculo propio.

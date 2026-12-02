# Profesional SCD2 (CR-4)

`jobs/transformacion/scd2.py` construye la historia de `especialidad` como
DataFrame y asocia citas a la versión que existía al crearlas. El atributo
`activo` se valida como parte del snapshot E0-1, pero no forma parte de E0-3 ni
genera versiones.

## Construcción de versiones

`construir_versiones(snapshots)` aplica este algoritmo:

1. Valida exactamente el esquema E0-1 de `profesionales` y proyecta clínica,
   profesional, especialidad y `actualizado_en`. Elimina fotos idénticas.
2. Trabaja por `(clinica_id, profesional_id)`, ordena por `actualizado_en` y usa
   `lag` para conservar la primera foto y los cambios de especialidad. La
   especialidad desempata fotos del mismo instante sin usar el orden físico.
   Repetir un cambio o un snapshot completo no crea otra versión.
3. Calcula `vigente_hasta` con `lead` **sobre los cambios**, no sobre las fotos
   repetidas. Las vigencias son `[vigente_desde, vigente_hasta)`: el fin de una
   versión es el inicio de la siguiente, sin solape. Solo la última tiene
   `vigente_hasta = NULL` y `es_actual = true`.
4. Devuelve exactamente `profesional_sk`, `profesional_id`, `clinica_id`,
   `especialidad`, `vigente_desde`, `vigente_hasta` y `es_actual`.

La clave identifica una versión, no solamente al profesional:

```sql
substr(sha2(concat(clinica_id,'|',profesional_id,'|',unix_micros(vigente_desde)),256),1,16)
```

Spark calcula el hash y los microsegundos UTC. No intervienen secuencias ni el
orden físico del lote; reconstruir completamente con la misma entrada conserva
claves e historia, incluso si los snapshots están duplicados.

## Asociación histórica de citas

`asociar_profesional(citas, versiones)` valida las citas E0-1 y hace `LEFT JOIN`
por la clave compuesta y el instante de negocio `creado_en`:

```text
citas.clinica_id = versiones.clinica_id
AND citas.profesional_id = versiones.profesional_id
AND citas.creado_en >= versiones.vigente_desde
AND (versiones.vigente_hasta IS NULL OR citas.creado_en < versiones.vigente_hasta)
```

El `LEFT JOIN` conserva una cita sin versión aplicable con `profesional_sk`
nulo. Con vigencias válidas, el predicado pertenece a lo sumo a un intervalo y
no multiplica la cita. La salida conserva todas las columnas originales, en su
orden, y añade solo `profesional_sk`; no repite columnas de join ni agrega
`especialidad`.

Se usa `creado_en`, no `actualizado_en` ni el estado más reciente: cambiar una
cita de `reservada` a `reprogramada` no la traslada a la especialidad actual.
El hecho completo y su integración con esta asociación corresponden a CR-5.

## Pruebas

Las cuatro `test_SCD2_*` de `etapa2/tests/test_transformacion.py` usan los dos
snapshots de control y el estado de citas derivado con validación y dedup:

- cambio repetido: p2 conserva dos versiones, p1/p3/p4 una, con SK recalculadas
  independientemente y los instantes de `esperado.json`;
- vigencias: una sola actual por clave, continuidad y ausencia de solapes;
- asociación: 13 citas sin multiplicación; c03/c04 conservan medicina general y
  c05 usa cardiología;
- estabilidad histórica: c04 reservada y reprogramada comparte la SK histórica,
  aun después del cambio a cardiología.

## Límites

**No se soportan correcciones retroactivas del historial ya publicado ni la
reasociación de hechos ya publicados.** La primera foto observada no prueba el
inicio real de una vigencia anterior: `vigente_desde` es su `actualizado_en`, no
una inferencia sobre el pasado. CR-4 verifica lógica en DataFrames; todavía no
escribe la dimensión en Parquet ni la registra en Hive Metastore, y no afirma la
integración con hechos ni el pipeline completo.

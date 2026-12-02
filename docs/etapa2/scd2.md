# Profesional SCD2 (CR-4)

`jobs/transformacion/scd2.py` construye la historia de `especialidad` como
DataFrame y asocia citas a la versión que existía al crearlas. El atributo
`activo` se valida como parte del snapshot E0-1, pero no forma parte de E0-3 ni
genera versiones.

## Construcción de versiones

`construir_versiones(snapshots)` aplica este algoritmo:

1. Valida nombres y tipos del esquema E0-1 de `profesionales`. Antes de construir,
   exige no nulos `clinica_id`, `profesional_id`, `especialidad` y
   `actualizado_en`; cualquier ausencia lanza `HistoriaProfesionalInvalida`
   (`ValueError`) con un diagnóstico claro.
2. Proyecta esos cuatro atributos y elimina fotos idénticas. Si quedan dos
   especialidades distintas para la misma `(clinica_id, profesional_id,
   actualizado_en)`, lanza `HistoriaProfesionalInvalida`: no crea claves ni
   vigencias duplicadas ni desempata por orden físico.
3. Trabaja por `(clinica_id, profesional_id)`, ordena por `actualizado_en` y usa
   `row_number` para reconocer la primera foto. `lag(especialidad)` detecta los
   cambios posteriores; ya no se usa `lag(actualizado_en) IS NULL`, que confundía
   la primera foto con un timestamp nulo. Repetir un cambio o un snapshot
   completo no crea otra versión.
4. Calcula `vigente_hasta` con `lead` **sobre los cambios**, no sobre las fotos
   repetidas. Las vigencias son `[vigente_desde, vigente_hasta)`: el fin de una
   versión es el inicio de la siguiente, sin solape. Solo la última tiene
   `vigente_hasta = NULL` y `es_actual = true`.
5. Devuelve exactamente `profesional_sk`, `profesional_id`, `clinica_id`,
   `especialidad`, `vigente_desde`, `vigente_hasta` y `es_actual`.

La clave identifica una versión, no solamente al profesional:

```sql
substr(sha2(concat(clinica_id,'|',profesional_id,'|',unix_micros(vigente_desde)),256),1,16)
```

Spark calcula el hash y los microsegundos UTC. No intervienen secuencias ni el
orden físico del lote; reconstruir completamente con la misma entrada conserva
claves e historia, incluso si los snapshots están duplicados.

## Asociación histórica de citas

`asociar_profesional(citas, versiones)` conserva su API: valida las citas E0-1 y
hace `LEFT JOIN` por la clave compuesta y el instante de negocio `creado_en`:

```text
citas.clinica_id = versiones.clinica_id
AND citas.profesional_id = versiones.profesional_id
AND citas.creado_en >= versiones.vigente_desde
AND (versiones.vigente_hasta IS NULL OR citas.creado_en < versiones.vigente_hasta)
```

El `LEFT JOIN` conserva una cita sin versión aplicable con `profesional_sk`
nulo. La salida mantiene todas las columnas originales, en su orden, y añade solo
`profesional_sk`; no repite columnas de join ni agrega `especialidad`.

La construcción del hecho en CR-5 es la frontera que rechaza esa ausencia:
`particiones.construir_hechos` lanza `SinVigenciaProfesional` si no hay una
vigencia que contenga `creado_en`, y `ValueError` si una asociación multiplica
filas. Por tanto, un hecho no se entrega con SK profesional nula.

**Política anterior a la primera vigencia conocida:** el lote no se prepara. No
se asigna la primera o la versión actual, no se retrocede `vigente_desde` y no se
crea una SK sintética. Para cargar esas citas hay que extraer primero un snapshot
que cubra su `creado_en`; si esa historia no existe en el origen, la ausencia se
declara y nunca se sustituye por una vigencia inventada. La prueba `cita anterior
a toda vigencia` fija este comportamiento.

Se usa `creado_en`, no `actualizado_en` ni el estado más reciente: cambiar una
cita de `reservada` a `reprogramada` no la traslada a la especialidad actual.
La cita original conserva su versión histórica y su hija se asocia según su propio
`creado_en`.

## Conservación entre ejecuciones (CR-6)

`procesar_lote` conserva la historia completa en
`<Rutas.estado>/historial_profesionales/`, aun antes de publicar la dimensión.
Si no existe esa historia privada, usa `<Rutas.warehouse>/dim_profesional` como
fallback. Convierte **cada versión previa** a una foto E0-1 con
`actualizado_en=vigente_desde` y `activo=true`, la une al snapshot nuevo y vuelve
a llamar `construir_versiones`; no reduce el pasado a la última foto. Así se
conservan claves, especialidades y vigencias al procesar o repetir otro lote.
La escritura se completa en un hermano temporal y termina con rename. La prueba
E2-4 comprueba que p2 mantiene dos versiones y las mismas SK tras repetir el
incremental.

## Pruebas

Las cinco `test_SCD2_*` de `etapa2/tests/test_transformacion.py` usan los dos
snapshots de control y el estado de citas derivado con validación y dedup:

- cambio repetido: p2 conserva dos versiones, p1/p3/p4 una, con SK recalculadas
  independientemente y los instantes de `esperado.json`;
- vigencias: una sola actual por clave, continuidad y ausencia de solapes;
- asociación: 13 citas sin multiplicación; c03/c04 conservan medicina general y
  c05 usa cardiología;
- estabilidad histórica: c04 reservada y reprogramada comparte la SK histórica,
  aun después del cambio a cardiología;
- entradas inválidas: nulos obligatorios, especialidades contradictorias en el
  mismo instante, cita anterior a toda vigencia y asociaciones dimensionales
  ausentes o duplicadas se rechazan.

## Límites

**No se soportan correcciones retroactivas del historial ya publicado ni la
reasociación de hechos ya publicados.** La primera foto observada no prueba el
inicio real de una vigencia anterior: `vigente_desde` es su `actualizado_en`, no
una inferencia sobre el pasado. CR-6 ya conserva la historia privada y entrega
`dim_profesional` completa en el preparado, pero todavía no publica la dimensión
o el hecho como estrella visible en Parquet ni los registra en Hive Metastore;
tampoco reasocia hechos ya publicados. No afirma el pipeline completo.

# Warehouse: transformación y calidad

## CR-1 · Validación y cuarentena

`jobs/transformacion/validacion.py` valida DataFrames de citas contra el esquema
E0-1 y las referencias dimensionales. `validar_citas` devuelve dos DataFrames:
las válidas conservan exactamente sus columnas de entrada; las rechazadas
conservan todas esas columnas y añaden `motivo`. No hay descarte silencioso.

Los motivos se evalúan en este orden y solo se asigna el primero que aplique:

1. `clinica_vacia`: `clinica_id` nulo o vacío.
2. `estado_invalido`: estado nulo o fuera de `reservada`, `atendida`, `ausente`,
   `cancelada`, `reprogramada`.
3. `inicio_nulo`: `inicio` nulo.
4. `fecha_invalida`: `creado_en` nulo o `fin` anterior a `inicio`.
5. `profesional_inexistente`: no existe la referencia compuesta
   `(clinica_id, profesional_id)` en el snapshot de profesionales.
6. `servicio_inexistente`: no existe `(clinica_id, servicio_id)` en el snapshot
   de servicios, cuando ese DataFrame se suministra.

`fin` y `actualizado_en` pueden ser nulos. El snapshot de servicios es opcional
para reproducir el conjunto de control, que no incluye ese CSV; si se entrega,
la referencia sí se valida. Los snapshots con referencias repetidas no
multiplican las citas porque la validación usa sus claves distintas.

`escribir_cuarentena` escribe los rechazos en
`<Rutas.estado>/cuarentena/<loteId>.parquet` con PySpark en modo `overwrite` y
devuelve la ruta como texto. Reprocesar el mismo lote sustituye su cuarentena,
no acumula copias.

## CR-2 · Deduplicación y versiones entre ejecuciones

El orden de transformación es `validar_citas` → `deduplicar`: solo las citas
válidas entran a deduplicación. `jobs/transformacion/dedup.py` valida el esquema
E0-1 y devuelve `ResultadoDedup(vigentes, duplicados, obsoletas)`. Las tres
salidas conservan exactamente las columnas originales, sin motivo ni columnas
auxiliares.

Un duplicado exacto repite todas las columnas; se conserva una ocurrencia y las
copias restantes van a `duplicados`. Después se elige una sola fila por la clave
compuesta `(clinica_id, cita_id)`, priorizando `max(version)` dentro del lote.
Las versiones menores van a `obsoletas`; los empates usan un orden determinista
sin fusionar ni corregir conflictos.

Para comparar ejecuciones, `publicados` es el DataFrame del hecho ya publicado y
debe ser único por `(clinica_id, cita_id)`; puede contener columnas adicionales.
Una versión menor o igual que `version_aplicada` es obsoleta y solo una mayor
puede quedar vigente. Así, releer un lote después de persistir y recuperar esas
versiones no hace crecer el estado ni permite que una versión atrasada lo
retroceda.

Los conteos de `duplicados` y `obsoletas` corresponden a registros válidos y se
mantienen separados de `rechazadas` y de la cuarentena. La prueba de repetición
entre ejecuciones escribe y vuelve a leer las versiones publicadas en Parquet.

### Límites de estos bloques

CR-1 y CR-2 están verificados como funciones Spark. Esta unidad no escribe
hechos ni actualiza `version_aplicada`: todavía faltan la orquestación de
`procesar`, la construcción de la estrella, la publicación, el CLI y la
integración del DAG. E2-5, CA3 y CA5 permanecen parciales; no se afirma su
comportamiento de punta a punta.

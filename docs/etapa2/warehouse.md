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

### Límites de este bloque

CR-1 cubre únicamente validación y persistencia de rechazos. Todavía no incluye
deduplicación, resolución de versiones atrasadas, construcción de la estrella,
publicación, CLI ni integración del DAG. Por tanto E2-5 y CA5 permanecen
parciales hasta completar CR-2 y el resto del pipeline.

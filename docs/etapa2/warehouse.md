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

## CR-3 · Dimensiones y calendario

`jobs/transformacion/dimensiones.py` ofrece `dim_clinica`, `dim_servicio` y
`dim_fecha`, además del helper Spark `clave_tenant`. Las claves de clínica y
servicio usan `substr(sha2(concat(clinica_id,'|',entidad_id),256),1,16)`; en
clínica, `entidad_id = clinica_id`. Así se conservan al reconstruir desde el
mismo snapshot, sin `hashlib` ni identificadores aleatorios en producción.

`dim_clinica` y `dim_servicio` validan exactamente las columnas E0-1 y devuelven
solo las columnas E0-3, una por `clinica_id` y por `(clinica_id, servicio_id)`,
respectivamente. Repetir filas idénticas del snapshot no duplica la dimensión.
`zona_horaria` se valida como parte de la entrada de clínicas, pero no forma
parte de la salida E0-3.

`dim_fecha` genera con Spark los 1461 días de 2024-01-01 a 2027-12-31, sin bucles
Python por día ni depender de fechas presentes en hechos. `fecha_sk` es entero
`YYYYMMDD`, `fecha` es `DateType`, el trimestre es 1–4, el día ISO es lunes=1 a
domingo=7 y el fin de semana corresponde a sábado/domingo. La conversión de
`creado_en` e `inicio` a sus roles de fecha y a las particiones `anio/mes` usa
`America/Costa_Rica`, según E0-3.

## CR-4 · Profesional SCD2

`jobs/transformacion/scd2.py` construye una versión por cambio de especialidad
para cada `(clinica_id, profesional_id)`. Usa vigencias `[desde, hasta)`, una
sola versión actual y una SK por versión derivada de clínica, profesional e
inicio. Las repeticiones no agregan historia y la reconstrucción conserva las
claves. `asociar_profesional` enlaza cada cita por `creado_en`, sin trasladarla
a la versión actual cuando solo cambia su estado. Algoritmo, pruebas y límites:
[`scd2.md`](scd2.md).

### Límites de CR-1 a CR-4

CR-1 a CR-4 están verificados como funciones Spark. Las dimensiones todavía no
escriben Parquet, no registran Metastore y no agregan DDL. Aún faltan los hechos
(CR-5), la orquestación de `procesar`, la publicación, el CLI y la integración
del DAG. E2-5, E2-7 y R7 permanecen parciales, igual que CA3 y CA5; no se afirma
persistencia dimensional, integración con hechos, una estrella publicada ni un
comportamiento de punta a punta.

# Warehouse: transformación y calidad

## CR-1 · Validación y cuarentena

`jobs/transformacion/validacion.py` valida DataFrames de citas contra el esquema
E0-1 y las referencias dimensionales. `validar_esquema` es la comprobación
reutilizable de nombres y tipos físicos contra `jobs.comun.esquema.schema_spark`;
la usan validación, deduplicación y los constructores de snapshots. Un nombre o
tipo incorrecto lanza `EsquemaInvalido`: no se castea ni se coercionan datos para
hacerlos caber.

`validar_citas` devuelve dos DataFrames: las válidas conservan exactamente sus
columnas de entrada; las rechazadas conservan todas esas columnas y añaden
`motivo`. No hay descarte silencioso. Los motivos se evalúan en este orden y solo
se asigna el primero que aplique:

1. `clinica_vacia`: `clinica_id` nulo, vacío o compuesto solo por espacios.
2. `cita_invalida`: `cita_id` nulo, vacío o compuesto solo por espacios.
3. `version_invalida`: `version` nula o menor o igual que cero.
4. `estado_invalido`: estado nulo o fuera de `reservada`, `atendida`, `ausente`,
   `cancelada`, `reprogramada`.
5. `inicio_nulo`: `inicio` nulo.
6. `fecha_invalida`: `creado_en` nulo o `fin` anterior a `inicio`.
7. `profesional_inexistente`: no existe la referencia compuesta
   `(clinica_id, profesional_id)` en el snapshot de profesionales.
8. `servicio_inexistente`: no existe `(clinica_id, servicio_id)` en el snapshot
   de servicios, cuando ese DataFrame se suministra.

`fin` y `actualizado_en` pueden ser nulos. El snapshot de servicios es opcional
para reproducir el conjunto de control, que no incluye ese CSV; si se entrega,
la referencia sí se valida. Los snapshots con referencias repetidas no
multiplican las citas porque la validación usa sus claves distintas. Los nuevos
motivos no alteran los cuatro rechazos esperados del control.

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
Las versiones menores van a `obsoletas`. Si, tras retirar duplicados exactos,
quedan contenidos distintos para la misma `(clinica_id, cita_id, version)`, se
lanza `ConflictoVersion` (`ValueError`); ya no hay desempate ni orden físico que
seleccione arbitrariamente una de ellas.

Para comparar ejecuciones, `publicados` es el DataFrame del hecho ya publicado y
debe ser único por `(clinica_id, cita_id)`. Una versión menor es obsoleta y solo
una mayor puede quedar vigente. Una versión igual con el mismo contenido también
es obsoleta, lo que hace idempotente la repetición. Si difiere del hecho
publicado, lanza `ConflictoVersion`. La comparación es null-safe sobre `estado`,
`cita_origen_id`, `creado_en`, `inicio` y `fin`, además de `profesional_id`,
`servicio_id` y `actualizado_en` cuando están presentes en ambos lados. Las
proyecciones antiguas que solo tienen clave y `version_aplicada` siguen siendo
válidas: no se exigen columnas comparables ausentes.

Los conteos de `duplicados` y `obsoletas` corresponden a registros válidos y se
mantienen separados de `rechazadas` y de la cuarentena. La prueba de repetición
entre ejecuciones escribe y vuelve a leer las versiones publicadas en Parquet.

## CR-3 · Dimensiones y calendario

`jobs/transformacion/dimensiones.py` ofrece `dim_clinica`, `dim_servicio` y
`dim_fecha`, además del helper Spark `clave_tenant`. Las claves de clínica y
servicio usan `substr(sha2(concat(clinica_id,'|',entidad_id),256),1,16)`; en
clínica, `entidad_id = clinica_id`. Así se conservan al reconstruir desde el
mismo snapshot, sin `hashlib` ni identificadores aleatorios en producción.

`dim_clinica` y `dim_servicio` validan nombres y tipos E0-1 y devuelven solo las
columnas E0-3, una por `clinica_id` y por `(clinica_id, servicio_id)`,
respectivamente. Repetir filas idénticas del snapshot no duplica la dimensión.
`zona_horaria` se valida como parte de la entrada de clínicas, pero no forma
parte de la salida E0-3.

`dim_fecha` genera con Spark los 1461 días de 2024-01-01 a 2027-12-31, sin bucles
Python por día ni depender de fechas presentes en hechos. `fecha_sk` es entero
`YYYYMMDD`, `fecha` es `DateType`, el trimestre es 1–4, el día ISO es lunes=1 a
domingo=7 y el fin de semana corresponde a sábado/domingo.

## CR-4 · Profesional SCD2

`jobs/transformacion/scd2.py` construye una versión por cambio de especialidad
para cada `(clinica_id, profesional_id)`. Usa vigencias `[desde, hasta)`, una
sola versión actual y una SK por versión derivada de clínica, profesional e
inicio. Las repeticiones no agregan historia y la reconstrucción conserva las
claves. `asociar_profesional` enlaza cada cita por `creado_en`, sin trasladarla
a la versión actual cuando solo cambia su estado. Algoritmo, validaciones,
pruebas y límites: [`scd2.md`](scd2.md).

## CR-5 · Hechos y particiones afectadas

`jobs/transformacion/particiones.py` integra citas válidas con las dimensiones
E0-3 ya construidas. `construir_hechos(citas, clinicas, servicios,
profesionales)` reutiliza `deduplicar` para conservar la última versión, asocia
clínica y servicio por sus claves compuestas y profesional mediante
`scd2.asociar_profesional` por `creado_en`. Devuelve exactamente:

```text
cita_sk, cita_id, clinica_id, clinica_sk, profesional_sk, servicio_sk,
fecha_creacion_sk, fecha_atencion_sk, cita_origen_id, estado,
version_aplicada, creado_en, inicio, fin, duracion_minutos,
horas_anticipacion, anio, mes
```

Hay una fila por `(clinica_id, cita_id)`; `version_aplicada` es `bigint` y
`anio/mes` son enteros. `cita_sk`, `clinica_sk` y `servicio_sk` usan
`dimensiones.clave_tenant`; `profesional_sk` identifica la versión SCD2 vigente
al crear la cita. Una cita anterior a toda vigencia lanza
`SinVigenciaProfesional` (`ValueError`). Falta de clínica o servicio y cualquier
asociación que multiplique filas lanzan `ValueError`; no se publica una SK nula.

Las fechas `YYYYMMDD`, los roles `fecha_creacion_sk`/`fecha_atencion_sk` y las
particiones `anio/mes` se calculan desde los timestamps en la zona de sesión
`America/Costa_Rica`. Las sesiones del transformador y sus pruebas usan
`jobs.comun.spark.sesion_prueba`, que fija explícitamente
`spark.sql.session.timeZone=America/Costa_Rica`; esto cubre también un instante
UTC que cae en el día o mes anterior en Costa Rica.

La anticipación conserva fracciones y no lee una duración del cuerpo ni redondea:

```text
horas_anticipacion =
  (unix_micros(inicio) - unix_micros(creado_en)) / 3_600_000_000.0
```

`duracion_minutos` proviene de la dimensión de servicio.
`particiones_afectadas(nuevos, publicados)` devuelve `anio, mes` distintos de las
filas nuevas y de las versiones publicadas con las mismas claves. Así, un cambio
de mes incluye origen y destino; un `publicados` vacío conserva el esquema y
devuelve solo las particiones nuevas. Ninguna de estas funciones escribe ni
publica datos.

## CR-6 · Carga histórica e incremental

`jobs/transformacion/procesar.py` expone
`procesar_lote(lote_id, rutas, spark) -> Resultado` y el CLI E0-4
`python -m jobs.transformacion.procesar --lote <id>`. Primero verifica el lote con
`manifiesto.verificar`, exige que `loteId` coincida, que `filas` contenga
exactamente las cuatro fuentes y que cada directorio Parquet exista, tenga el
conteo declarado y cumpla nombres/tipos E0-1. Un incumplimiento ocurre antes de
crear el preparado. La cuarentena conserva su ruta CR-1 y se escribe también
cuando no hay rechazos.

La carga histórica (`corteDesde=null`) y la incremental recorren exactamente el
mismo código; el corte lo produce EL-3, no se duplica aquí. Los hechos visibles
de `<Rutas.warehouse>/hecho_cita`, si existen, alimentan `dedup.deduplicar`:
una versión repetida o atrasada no genera hecho y el solape entre cargas queda
absorbido. `aplicadas` cuenta solo hechos nuevos o de versión mayor;
`particiones` reúne los destinos nuevos y los orígenes publicados de las mismas
claves. `leidas` cuenta las filas crudas y `validas = leidas - rechazadas`, sin
descontar duplicados ni obsoletas.

La forma que consume CR-7 es:

```text
<Rutas.estado>/preparados/<loteId>/
├── hechos/                 # E0-3 + anio/mes; solo versiones por aplicar
├── dim_fecha/              # dimensiones completas
├── dim_clinica/
├── dim_servicio/
├── dim_profesional/
└── _PREPARADO.json         # loteId + leidas/validas/rechazadas/aplicadas/particiones
```

Todo se escribe en un hermano temporal. `_PREPARADO.json` se completa antes del
rename que hace visible el directorio final; al reprocesar, el preparado anterior
solo se sustituye después de completar el nuevo. La historia SCD2 completa se
guarda igualmente por temporal+rename en
`<Rutas.estado>/historial_profesionales/`. Antes de leer esa historia y antes de
sustituir historia o preparado, `_recuperar_directorio` resuelve un corte entre
los dos rename: restaura el respaldo si falta el destino y lo elimina si el nuevo
destino ya quedó completo. El reintento no parte de una historia vacía ni deja
respaldos ambiguos. Ni esta escritura ni la cuarentena
modifican hechos o dimensiones visibles, `generacion.json` ni el registro de
publicación. El CLI devuelve `0` únicamente cuando preparado e historia quedaron
completos; validación devuelve `2` e infraestructura `3`.

## CR-7 · Publicación recuperable

`jobs/publicacion/publicar.py` expone `publicar_lote(lote_id, rutas, spark,
dry_run)` y el CLI `python -m jobs.publicacion.publicar --lote <id> [--dry-run]`.
Antes de tocar el warehouse valida el `_PREPARADO.json` de CR-6, los esquemas
E0-3, la unicidad `(clinica_id, cita_id)`, las referencias a las cuatro
dimensiones y que ninguna versión publicada sea mayor que la del lote.
`--dry-run` hace todas las comprobaciones y reporta `aplicadas=0` sin crear
aviso, staging ni registro.

Antes de reconstruir staging, `recuperar_respaldos` restaura cualquier partición
cuyo rename original quedó a medias; si recuperó alguna, se releen los hechos
visibles y se recalculan las particiones origen/destino. Después se arma cada
partición completa en
`<warehouse>/_publicacion/<publicacion_id>/anio=…/mes=…` combinando los hechos
nuevos con las filas ajenas ya visibles y retirando las claves reemplazadas;
valida el resultado y recién entonces lo aplica. Así el corte no pierde citas
ajenas al lote. El aviso
`_estado/publicacion.pendiente.json` se crea de forma exclusiva antes de mutar
nada y `publicacion.jsonl` anota `pendiente`, cada `completa` y `finalizada`.
Cada partición se sustituye por rename, con respaldo `.anterior-*` que se
recupera si el proceso muere; las dimensiones completas se sustituyen igual.
Al terminar se actualizan `generacion.json`, `lotes_aplicados.jsonl` y
`<warehouse>/ultima_carga`. Si el lote ya está registrado y no tiene aviso
pendiente, repetir es un no-op: no reconstruye staging, no reescribe particiones
y conserva `completado_en`, la generación y el diario. Si el aviso queda de una
ejecución interrumpida, `spark.sesion_desde_warehouse` rechaza leer y un
reintento con el mismo lote completa la publicación pendiente.

`test_publicacion.py` publica dos lotes reales, concilia los cuatro indicadores
contra el oráculo, comprueba idempotencia, cambio de partición con filas ajenas,
corte a mitad, bloqueo de lectores, reintento y dry-run/CLI.

## CR-8 · Catálogo Hive

`etapa2/ddl/01_metastore.sql` crea la base `analitica` y seis tablas `EXTERNAL
... STORED AS PARQUET LOCATION` sobre el volumen de CR-7: `hecho_cita`
(particionada por `anio/mes`), las cuatro dimensiones y `ultima_carga`. El DDL
se aplica con `jobs.catalogo.registrar`, que sustituye
`${ETL_WAREHOUSE_DIR}` por la ruta real; nunca se edita la ruta a mano.

`02_particiones.sql` ejecuta `MSCK REPAIR TABLE analitica.hecho_cita SYNC
PARTITIONS`: agrega las desconocidas y retira del catálogo las que perdieron su
directorio. La alternativa dirigida usa `ADD IF NOT EXISTS ... LOCATION` si la
partición existe y `DROP IF EXISTS` si fue eliminada físicamente. Ambas son
idempotentes y se pueden repetir tras cada lote, incluso si ya no queda ninguna
partición. `verificar` exige las seis tablas; el CLI es
`python -m jobs.catalogo.registrar [--particiones 2026-10,2026-11]`.

`HIVE_METASTORE_URI` tiene prioridad. Sin esa variable ni `ETL_METASTORE_DIR`, la
sesión usa `thrift://$E2_METASTORE_HOST:9083` (host `hive-metastore` por defecto),
el mismo catálogo que Spark Thrift/Superset de MA. Para pruebas sin ese servicio,
definir `ETL_METASTORE_DIR` activa un Derby embebido en ese directorio.

La integración con el catálogo compartido está hecha (I-1): el DAG publica con
CR-7 y registra con CR-8 sobre `thrift://hive-metastore:9083`. Si una tabla
existe con otra `LOCATION` (p. ej. el layout antiguo de la fixture),
`registrar._corregir_ubicaciones` la recrea antes de aplicar el DDL.

`test_catalogo.py` publica dos lotes reales, aplica el DDL, consulta las tablas
por nombre y repite la consulta en una segunda sesión Spark, sin vistas
temporales ni `spark.read.parquet` en el cliente.

### Límites de CR-1 a CR-8

CR-6, CR-7 y CR-8 están verificados con dos lotes escritos por
`jobs.extraccion.lote`, Parquet publicados localmente y un Metastore Derby
embebido; además, la integración I-1…I-4 corrió el DAG real contra el OLTP y el
Metastore compartido (`test_E2_6_corrida_dag_real_lote_oltp`). Lo que no está
resuelto: la interrupción **física** de una tarea de Airflow (se prueba el
corte en publicación con un fallo inyectado) y el cambio de especialidad
originado por la API (no hay endpoint; SCD2 se prueba con snapshots y con un
`UPDATE` SQL fuera de la API).

-- Catálogo Hive del warehouse MediCitas (CR-8, E2-7).
-- ${ETL_WAREHOUSE_DIR} lo sustituye jobs.catalogo.registrar; nunca se edita a mano.
-- Las tablas son EXTERNAL: el metastore guarda esquema, ubicación y particiones,
-- pero los datos siguen en el volumen Parquet compartido.
CREATE DATABASE IF NOT EXISTS analitica;

CREATE EXTERNAL TABLE IF NOT EXISTS analitica.hecho_cita (
  cita_sk string,
  cita_id string,
  clinica_id string,
  clinica_sk string,
  profesional_sk string,
  servicio_sk string,
  fecha_creacion_sk int,
  fecha_atencion_sk int,
  cita_origen_id string,
  estado string,
  version_aplicada bigint,
  creado_en timestamp,
  inicio timestamp,
  fin timestamp,
  duracion_minutos bigint,
  horas_anticipacion double
)
PARTITIONED BY (anio int, mes int)
STORED AS PARQUET
LOCATION '${ETL_WAREHOUSE_DIR}/hecho_cita';

CREATE EXTERNAL TABLE IF NOT EXISTS analitica.dim_fecha (
  fecha_sk int,
  fecha date,
  anio int,
  mes int,
  trimestre int,
  dia_semana int,
  es_fin_semana boolean
)
STORED AS PARQUET
LOCATION '${ETL_WAREHOUSE_DIR}/dim_fecha';

CREATE EXTERNAL TABLE IF NOT EXISTS analitica.dim_clinica (
  clinica_sk string,
  clinica_id string,
  identificador string,
  nombre string
)
STORED AS PARQUET
LOCATION '${ETL_WAREHOUSE_DIR}/dim_clinica';

CREATE EXTERNAL TABLE IF NOT EXISTS analitica.dim_servicio (
  servicio_sk string,
  servicio_id string,
  clinica_id string,
  nombre string,
  duracion_minutos bigint,
  especialidad string
)
STORED AS PARQUET
LOCATION '${ETL_WAREHOUSE_DIR}/dim_servicio';

CREATE EXTERNAL TABLE IF NOT EXISTS analitica.dim_profesional (
  profesional_sk string,
  profesional_id string,
  clinica_id string,
  especialidad string,
  vigente_desde timestamp,
  vigente_hasta timestamp,
  es_actual boolean
)
STORED AS PARQUET
LOCATION '${ETL_WAREHOUSE_DIR}/dim_profesional';

CREATE EXTERNAL TABLE IF NOT EXISTS analitica.ultima_carga (
  lote_id string,
  completado_en timestamp,
  leidas bigint,
  validas bigint,
  rechazadas bigint,
  aplicadas bigint
)
STORED AS PARQUET
LOCATION '${ETL_WAREHOUSE_DIR}/ultima_carga';

-- Barrera de publicación (E2-8/CA4): 'pendiente' mientras se reescriben
-- dimensiones y particiones; 'completo' al terminar. Los datasets virtuales
-- de Superset exigen 'completo' y fallan en vez de servir mezclas.
CREATE EXTERNAL TABLE IF NOT EXISTS analitica.estado_publicacion (
  estado string,
  publicacion_id string,
  generacion bigint,
  actualizado_en timestamp
)
STORED AS PARQUET
LOCATION '${ETL_WAREHOUSE_DIR}/estado_publicacion';

-- Sincroniza las particiones anio/mes publicadas por CR-7. Es idempotente:
-- añade las desconocidas y retira las cuyo directorio ya no existe.
-- La variante dirigida (ALTER TABLE ... ADD/DROP IF EXISTS PARTITION) la usa
-- jobs.catalogo.registrar cuando recibe las particiones de una publicación.
MSCK REPAIR TABLE analitica.hecho_cita SYNC PARTITIONS;

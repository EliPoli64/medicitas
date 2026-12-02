-- Registra las particiones anio/mes publicadas por CR-7. Es idempotente:
-- MSCK REPAIR TABLE solo añade las que el metastore todavía no conoce.
-- La variante dirigida (ALTER TABLE ... ADD IF NOT EXISTS PARTITION) la usa
-- jobs.catalogo.registrar cuando recibe las particiones de una publicación.
MSCK REPAIR TABLE analitica.hecho_cita;

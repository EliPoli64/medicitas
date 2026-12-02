-- MediCitas — Migración 10: MAINTAIN sobre "Cita" para el candado del corte (E2-2).
--
-- En PostgreSQL 18, LOCK TABLE ... IN SHARE MODE exige MAINTAIN, UPDATE,
-- DELETE o TRUNCATE (LockTableAclCheck). MAINTAIN es el menor: no permite
-- leer ni modificar filas. REFERENCES no habilita ese candado en esta versión.
-- Habilita el LOCK SHARE del extractor (jobs/extraccion/candado.py).
-- INSERT, UPDATE y DELETE siguen denegados. Es idempotente.

REVOKE REFERENCES ON "Cita" FROM medicitas_etl;
GRANT MAINTAIN ON "Cita" TO medicitas_etl;

-- MediCitas — Migración 11: privilegios por columna de la cuenta ETL (E2-10).
--
-- La migración 09 concedía SELECT a nivel de tabla sobre "Cita", lo que dejaba
-- leer "pacienteId", "motivoCancelacion" y "canceladaPorUsuarioId" aunque el
-- extractor nunca los seleccione. E2-10 prohíbe que esas columnas salgan del
-- OLTP, también para la credencial que viaja en spark/airflow.
--
-- Se revoca el SELECT de tabla y se concede solo la lista E0-1. Las columnas
-- que el contrato no copia (usuarioId, creadoEn, codigo) quedan fuera.
-- Idempotente: repetir la migración deja el mismo conjunto.

REVOKE SELECT ON
    "Cita",
    "Clinica",
    "Profesional",
    "Servicio",
    "Especialidad"
FROM medicitas_etl;

GRANT SELECT (
    "id", "clinicaId", "profesionalId", "servicioId", "creadoEn",
    "inicio", "fin", "estado", "citaOrigenId", "version", "actualizadoEn"
) ON "Cita" TO medicitas_etl;

GRANT SELECT (
    "id", "identificador", "nombre", "zonaHoraria"
) ON "Clinica" TO medicitas_etl;

GRANT SELECT (
    "id", "clinicaId", "especialidadId", "activo", "actualizadoEn"
) ON "Profesional" TO medicitas_etl;

GRANT SELECT (
    "id", "clinicaId", "nombre", "duracionMinutos", "especialidadId"
) ON "Servicio" TO medicitas_etl;

GRANT SELECT ("id", "nombre") ON "Especialidad" TO medicitas_etl;

-- m-04: la foto de dimensiones se toma bajo el mismo candado que las citas.
-- SHARE exige MAINTAIN (PG 18); no abre lectura ni escritura por sí mismo.
GRANT MAINTAIN ON
    "Clinica",
    "Profesional",
    "Servicio",
    "Especialidad"
TO medicitas_etl;

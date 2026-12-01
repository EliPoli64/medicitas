-- MediCitas — Migración 09: cuenta de extracción de permisos mínimos (E2-1, E2-10).
--
-- El pipeline lee el OLTP con una cuenta propia, nunca con la de la API ni con
-- el superusuario. Solo ve lo analítico: citas y dimensiones. Quedan fuera
-- pacientes, contactos, notas clínicas, usuarios y la bitácora, de modo que un
-- error en la capa analítica no puede copiar datos que la Etapa 2 prohíbe.
--
-- La cuenta se crea NOLOGIN a propósito: la contraseña se fija al arrancar
-- desde ETL_DB_PASSWORD (fuera del repositorio) y esa responsabilidad es del
-- bootstrap de Compose (E2-11). Así la migración no versiona ningún secreto.
--
-- BYPASSRLS se justifica: el extractor necesita ver todas las clínicas para
-- construir el warehouse. El aislamiento entre clínicas se impone en la
-- consulta analítica (Superset + RLS), no en la extracción (E2-10).
--
-- Es idempotente: si el rol existe, se le reajustan atributos y permisos.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medicitas_etl') THEN
        CREATE ROLE medicitas_etl NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END
$$;

ALTER ROLE medicitas_etl NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;

-- Ni un privilegio de más, incluso si el rol venía de una prueba anterior.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM medicitas_etl;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM medicitas_etl;
REVOKE ALL ON SCHEMA app FROM medicitas_etl;

DO $$
BEGIN
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM medicitas_etl', current_database());
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO medicitas_etl', current_database());
END
$$;

GRANT USAGE ON SCHEMA public TO medicitas_etl;

GRANT SELECT ON
    "Cita",
    "Clinica",
    "Profesional",
    "Servicio",
    "Especialidad"
TO medicitas_etl;

-- Las tablas que la Etapa 2 no debe ver quedan explícitas: si alguna vez se
-- amplía el GRANT de arriba, esta lista falla en voz alta en la prueba.
REVOKE ALL ON
    "Paciente",
    "ContactoPaciente",
    "NotaClinica",
    "Usuario",
    "Auditoria"
FROM medicitas_etl;

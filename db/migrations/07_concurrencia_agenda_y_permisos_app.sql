-- MediCitas — Migración 07: carrera I3, citas fuera de horario y EXECUTE mínimo.
--
-- pg_advisory_xact_lock serializa las mutaciones de una agenda
-- (clínica, profesional). En READ COMMITTED cada sentencia del trigger
-- toma una foto nueva al volver del lock, así la cita ve el bloqueo o el
-- horario ya confirmado. Un bloqueo sobre citas reservada ya confirmadas
-- sigue siendo válido (RF6): no las cancela.
--
-- Acortar, desactivar o borrar un horario rechaza el cambio si deja una
-- cita reservada futura sin ninguna franja activa que la cubra.
--
-- PUBLIC y los perfiles de la API pierden EXECUTE sobre el esquema app.
-- Se devuelve solo lo que el rol invoca: las políticas RLS, reprogramarCita
-- y los helpers que los triggers no-SECURITY DEFINER llaman con PERFORM
-- (el disparo del trigger no exige EXECUTE; la llamada interna sí).

ALTER DEFAULT PRIVILEGES IN SCHEMA app REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

CREATE OR REPLACE FUNCTION app."bloquearAgendaProfesional"(
    pClinicaId uuid,
    pProfesionalId uuid
)
RETURNS void
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtextextended(pClinicaId::text || ':' || pProfesionalId::text, 0)
    );
END;
$$;

CREATE OR REPLACE FUNCTION app."validarCitaEnHorario"()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
    vZona         text;
    vInicioLocal  timestamp;
    vFinLocal     timestamp;
    vDia          smallint;
BEGIN
    PERFORM app."bloquearAgendaProfesional"(NEW."clinicaId", NEW."profesionalId");

    SELECT c."zonaHoraria" INTO vZona
    FROM public."Clinica" c
    WHERE c."id" = NEW."clinicaId";

    vInicioLocal := NEW."inicio" AT TIME ZONE vZona;
    vFinLocal := NEW."fin" AT TIME ZONE vZona;
    vDia := EXTRACT(ISODOW FROM vInicioLocal)::smallint;

    IF vInicioLocal::date <> vFinLocal::date THEN
        RAISE EXCEPTION 'La cita no puede cruzar la medianoche';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM public."HorarioAtencion" h
        WHERE h."clinicaId" = NEW."clinicaId"
          AND h."profesionalId" = NEW."profesionalId"
          AND h."diaSemana" = vDia
          AND h."activo" = true
          AND h."vigenteDesde" <= vInicioLocal::date
          AND (h."vigenteHasta" IS NULL OR h."vigenteHasta" >= vInicioLocal::date)
          AND vInicioLocal::time >= h."horaInicio"
          AND vFinLocal::time <= h."horaFin"
    ) THEN
        RAISE EXCEPTION 'La cita no cae dentro del horario de atención del profesional';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public."Bloqueo" b
        WHERE b."clinicaId" = NEW."clinicaId"
          AND b."profesionalId" = NEW."profesionalId"
          AND tstzrange(b."inicio", b."fin", '[)')
              && tstzrange(NEW."inicio", NEW."fin", '[)')
    ) THEN
        RAISE EXCEPTION 'La cita cae dentro de un bloqueo de agenda';
    END IF;

    RETURN NEW;
END;
$$;

-- Bloquea la agenda de OLD y, si el profesional cambió, también la de NEW.
-- El orden lexicográfico de la clave evita el abrazo mortal entre dos movimientos.
CREATE OR REPLACE FUNCTION app."bloquearAgendaHorario"()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
    vOldKey text;
    vNewKey text;
BEGIN
    IF TG_OP = 'INSERT' THEN
        PERFORM app."bloquearAgendaProfesional"(NEW."clinicaId", NEW."profesionalId");
        RETURN NEW;
    END IF;

    IF TG_OP = 'DELETE' THEN
        PERFORM app."bloquearAgendaProfesional"(OLD."clinicaId", OLD."profesionalId");
        RETURN OLD;
    END IF;

    IF NEW."clinicaId" IS NOT DISTINCT FROM OLD."clinicaId"
       AND NEW."profesionalId" IS NOT DISTINCT FROM OLD."profesionalId" THEN
        PERFORM app."bloquearAgendaProfesional"(NEW."clinicaId", NEW."profesionalId");
        RETURN NEW;
    END IF;

    vOldKey := OLD."clinicaId"::text || ':' || OLD."profesionalId"::text;
    vNewKey := NEW."clinicaId"::text || ':' || NEW."profesionalId"::text;
    IF vOldKey < vNewKey THEN
        PERFORM app."bloquearAgendaProfesional"(OLD."clinicaId", OLD."profesionalId");
        PERFORM app."bloquearAgendaProfesional"(NEW."clinicaId", NEW."profesionalId");
    ELSE
        PERFORM app."bloquearAgendaProfesional"(NEW."clinicaId", NEW."profesionalId");
        PERFORM app."bloquearAgendaProfesional"(OLD."clinicaId", OLD."profesionalId");
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app."bloquearAgendaBloqueo"()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
    PERFORM app."bloquearAgendaProfesional"(NEW."clinicaId", NEW."profesionalId");
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app."validarCitasTrasCambioHorario"()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM public."Cita" ci
        JOIN public."Clinica" c ON c."id" = ci."clinicaId"
        WHERE ci."clinicaId" = OLD."clinicaId"
          AND ci."profesionalId" = OLD."profesionalId"
          AND ci."estado" = 'reservada'
          AND ci."inicio" >= now()
          AND NOT EXISTS (
              SELECT 1
              FROM public."HorarioAtencion" h
              WHERE h."clinicaId" = ci."clinicaId"
                AND h."profesionalId" = ci."profesionalId"
                AND h."activo" = true
                AND h."diaSemana" = EXTRACT(ISODOW FROM (ci."inicio" AT TIME ZONE c."zonaHoraria"))::smallint
                AND h."vigenteDesde" <= (ci."inicio" AT TIME ZONE c."zonaHoraria")::date
                AND (h."vigenteHasta" IS NULL OR h."vigenteHasta" >= (ci."inicio" AT TIME ZONE c."zonaHoraria")::date)
                AND (ci."inicio" AT TIME ZONE c."zonaHoraria")::time >= h."horaInicio"
                AND (ci."fin" AT TIME ZONE c."zonaHoraria")::time <= h."horaFin"
                AND (ci."inicio" AT TIME ZONE c."zonaHoraria")::date
                    = (ci."fin" AT TIME ZONE c."zonaHoraria")::date
          )
    ) THEN
        RAISE EXCEPTION 'El cambio de horario deja citas reservadas fuera del horario de atención';
    END IF;

    RETURN COALESCE(NEW, OLD);
END;
$$;

DROP TRIGGER IF EXISTS "HorarioAtencionBloquearAgenda" ON "HorarioAtencion";
CREATE TRIGGER "HorarioAtencionBloquearAgenda"
    BEFORE INSERT OR UPDATE OR DELETE ON "HorarioAtencion"
    FOR EACH ROW EXECUTE FUNCTION app."bloquearAgendaHorario"();

DROP TRIGGER IF EXISTS "BloqueoBloquearAgenda" ON "Bloqueo";
CREATE TRIGGER "BloqueoBloquearAgenda"
    BEFORE INSERT ON "Bloqueo"
    FOR EACH ROW EXECUTE FUNCTION app."bloquearAgendaBloqueo"();

DROP TRIGGER IF EXISTS "HorarioAtencionValidarCitasReservadas" ON "HorarioAtencion";
CREATE TRIGGER "HorarioAtencionValidarCitasReservadas"
    AFTER UPDATE OR DELETE ON "HorarioAtencion"
    FOR EACH ROW EXECUTE FUNCTION app."validarCitasTrasCambioHorario"();

-- Reaplicable: el seed vuelve a correr esta migración tras el initdb.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'BloqueoSinSolapeProfesional'
          AND conrelid = '"Bloqueo"'::regclass
    ) THEN
        ALTER TABLE "Bloqueo"
            ADD CONSTRAINT "BloqueoSinSolapeProfesional"
            EXCLUDE USING gist (
                "clinicaId" WITH =,
                "profesionalId" WITH =,
                tstzrange("inicio", "fin", '[)') WITH &&
            );
    END IF;
END
$$;

DROP INDEX IF EXISTS "AgendaVersionProfesionalIdx";

REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA app FROM PUBLIC, medicitas_app, medicitas_recepcion, medicitas_adm_clinica, medicitas_profesional;

GRANT EXECUTE ON FUNCTION app.tenant_visible(uuid) TO
    medicitas_app,
    medicitas_recepcion,
    medicitas_profesional,
    medicitas_adm_clinica,
    medicitas_adm_plataforma;

GRANT EXECUTE ON FUNCTION app."reprogramarCita"(uuid, uuid, timestamptz, uuid, uuid)
    TO medicitas_recepcion, medicitas_adm_clinica;

-- Lo llaman validarCitaEnHorario, bloquearAgendaHorario y bloquearAgendaBloqueo.
GRANT EXECUTE ON FUNCTION app."bloquearAgendaProfesional"(uuid, uuid) TO
    medicitas_recepcion,
    medicitas_profesional,
    medicitas_adm_clinica;

-- Lo llaman los triggers de versión, que no son SECURITY DEFINER.
GRANT EXECUTE ON FUNCTION app."incrementarAgendaVersion"(uuid, uuid) TO
    medicitas_recepcion,
    medicitas_profesional,
    medicitas_adm_clinica;

GRANT EXECUTE ON FUNCTION app."incrementarAgendaVersionPorServicio"(uuid, uuid)
    TO medicitas_adm_clinica;

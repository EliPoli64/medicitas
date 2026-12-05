-- MediCitas — Migración 08: versión monotónica por cita (E2-1).
--
-- La extracción de Etapa 2 necesita una versión por cita para deduplicar entre
-- ejecuciones y evitar que un registro atrasado revierta un estado más
-- reciente (E2-5, E2-8). La versión la mantiene el mismo trigger que ya
-- prepara la cita, en la misma transacción del cambio de negocio: no hay
-- ventana en la que estado y versión se contradigan.
--
-- Reglas:
--   * nace en 1 y el trigger la fija siempre en el INSERT (un cliente no puede
--     inventarla),
--   * +1 en cada UPDATE confirmado de la fila (cancelar, finalizar, marcar
--     ausente o reprogramar la original),
--   * la cita hija de una reprogramación es otra cita: empieza en 1.
--
-- El índice (actualizadoEn, id) sostiene el corte incremental por keyset
-- (E2-2): se pide la ventana ordenada por ambas columnas y se desempata por id.

ALTER TABLE "Cita" ADD COLUMN IF NOT EXISTS "version" bigint NOT NULL DEFAULT 1;

ALTER TABLE "Cita" DROP CONSTRAINT IF EXISTS "CitaVersionPositiva";
ALTER TABLE "Cita" ADD CONSTRAINT "CitaVersionPositiva" CHECK ("version" >= 1);

CREATE INDEX IF NOT EXISTS "CitaActualizadoEnIdIdx" ON "Cita" ("actualizadoEn", "id");

CREATE OR REPLACE FUNCTION app."prepararCita"()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
    vDuracion integer;
BEGIN
    IF TG_OP = 'INSERT' THEN
        -- Una cita nueva siempre nace reservada (RF13). No se permite
        -- insertar directamente una cita atendida, ausente, cancelada o
        -- reprogramada.
        IF NEW."estado" IS DISTINCT FROM 'reservada' THEN
            RAISE EXCEPTION 'Una cita nueva debe crearse en estado reservada; se recibió %',
                NEW."estado";
        END IF;

        SELECT s."duracionMinutos" INTO vDuracion
        FROM public."Servicio" s
        WHERE s."id" = NEW."servicioId"
          AND s."clinicaId" = NEW."clinicaId"
          AND s."activo" = true;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'El servicio % no existe o no está activo en la clínica %',
                NEW."servicioId", NEW."clinicaId";
        END IF;

        IF NOT EXISTS (
            SELECT 1
            FROM public."Profesional" p
            WHERE p."id" = NEW."profesionalId"
              AND p."clinicaId" = NEW."clinicaId"
              AND p."activo" = true
        ) THEN
            RAISE EXCEPTION 'El profesional % no existe o no está activo en la clínica %',
                NEW."profesionalId", NEW."clinicaId";
        END IF;

        IF NOT EXISTS (
            SELECT 1
            FROM public."Paciente" p
            WHERE p."id" = NEW."pacienteId"
              AND p."clinicaId" = NEW."clinicaId"
              AND p."activo" = true
        ) THEN
            RAISE EXCEPTION 'El paciente % no existe o no está activo en la clínica %',
                NEW."pacienteId", NEW."clinicaId";
        END IF;

        IF NOT EXISTS (
            SELECT 1
            FROM public."ProfesionalServicio" ps
            WHERE ps."clinicaId" = NEW."clinicaId"
              AND ps."profesionalId" = NEW."profesionalId"
              AND ps."servicioId" = NEW."servicioId"
        ) THEN
            RAISE EXCEPTION 'El profesional % no está habilitado para el servicio %',
                NEW."profesionalId", NEW."servicioId";
        END IF;

        -- Refuerzo RF3/RF4: la asociación pudo quedar obsoleta si cambió la
        -- especialidad del profesional; la cita exige que sigan alineadas.
        IF NOT EXISTS (
            SELECT 1
            FROM public."Profesional" p
            JOIN public."Servicio" s
              ON s."id" = NEW."servicioId"
             AND s."clinicaId" = NEW."clinicaId"
            WHERE p."id" = NEW."profesionalId"
              AND p."clinicaId" = NEW."clinicaId"
              AND p."especialidadId" = s."especialidadId"
        ) THEN
            RAISE EXCEPTION 'El servicio % no corresponde a la especialidad del profesional %',
                NEW."servicioId", NEW."profesionalId";
        END IF;

        NEW."duracionMinutos" := vDuracion;
        NEW."fin" := NEW."inicio" + make_interval(mins => vDuracion);
        NEW."version" := 1;
        RETURN NEW;
    END IF;

    -- Una cita no se reprograma cambiando la fila: se marca reprogramada y se
    -- crea otra cita enlazada con citaOrigenId.
    IF NEW."clinicaId" IS DISTINCT FROM OLD."clinicaId"
       OR NEW."pacienteId" IS DISTINCT FROM OLD."pacienteId"
       OR NEW."profesionalId" IS DISTINCT FROM OLD."profesionalId"
       OR NEW."servicioId" IS DISTINCT FROM OLD."servicioId"
       OR NEW."inicio" IS DISTINCT FROM OLD."inicio"
       OR NEW."duracionMinutos" IS DISTINCT FROM OLD."duracionMinutos"
       OR NEW."citaOrigenId" IS DISTINCT FROM OLD."citaOrigenId"
    THEN
        RAISE EXCEPTION 'Los datos de la cita no se pueden modificar; use una reprogramación';
    END IF;

    NEW."fin" := OLD."fin";
    NEW."actualizadoEn" := now();
    NEW."version" := OLD."version" + 1;
    RETURN NEW;
END;
$$;

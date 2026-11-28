-- MediCitas — Migración 06: integridad de la reprogramación (RF10, E2-8).
--
-- Defensa en profundidad en el motor: una cita solo puede quedar en
-- 'reprogramada' si existe su cita nueva enlazada ("citaOrigenId" = id, misma
-- clínica). Antes un UPDATE directo liberaba el hueco sin cita hija y rompía el
-- enlace que la capa OLAP da por hecho. app."reprogramarCita" cumple la regla
-- porque inserta la hija en la misma transacción.
--
-- El trigger es CONSTRAINT diferido: se evalúa al COMMIT, así el orden interno
-- de app."reprogramarCita" (primero UPDATE, después INSERT) no importa.
-- Corre con los privilegios de quien invoca (sin SECURITY DEFINER): todos los
-- perfiles que pueden actualizar "Cita" tienen SELECT y la política RLS es solo
-- por clínica, así que ven la hija; no hace falta saltarse RLS.
--
-- También fija search_path en tres funciones de trigger que no lo tenían (sus
-- cuerpos solo usan now() y RAISE: no dependen de objetos fuera de pg_catalog).

CREATE OR REPLACE FUNCTION app."validarReprogramacionEnlazada"()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM public."Cita" h
        WHERE h."citaOrigenId" = NEW."id"
          AND h."clinicaId" = NEW."clinicaId"
    ) THEN
        RAISE EXCEPTION 'La cita % no puede quedar reprogramada sin una cita nueva enlazada; use app."reprogramarCita"',
            NEW."id";
    END IF;

    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS "CitaReprogramadaEnlazada" ON "Cita";
CREATE CONSTRAINT TRIGGER "CitaReprogramadaEnlazada"
    AFTER INSERT OR UPDATE OF "estado" ON "Cita"
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW
    WHEN (NEW."estado" = 'reprogramada')
    EXECUTE FUNCTION app."validarReprogramacionEnlazada"();

ALTER FUNCTION app."validarTransicionCita"() SET search_path = pg_catalog, public;
ALTER FUNCTION app."impedirMutacionAuditoria"() SET search_path = pg_catalog, public;
ALTER FUNCTION app."setActualizadoEn"() SET search_path = pg_catalog, public;

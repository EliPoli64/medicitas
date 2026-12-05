//go:build integration

package postgres

// Carrera I3, revalidación de horario, solape de bloqueos y EXECUTE mínimo
// del esquema app. Requiere PostgreSQL con las migraciones aplicadas.

import (
	"context"
	"database/sql"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"medicitas/api/internal/testsupport/env"
	"medicitas/api/internal/testsupport/fixtures"
)

func TestI3_CarreraCitaYBloqueoSerializada(t *testing.T) {
	db := env.OpenPostgres(t)
	db.SetMaxOpenConns(8)
	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	ctx := context.Background()

	tx1, err := db.BeginTx(ctx, nil)
	if err != nil {
		t.Fatalf("begin TX1: %v", err)
	}
	defer tx1.Rollback()
	if _, err := tx1.ExecContext(ctx, `
INSERT INTO "Bloqueo" ("clinicaId", "profesionalId", "inicio", "fin", "motivo", "creadoPorUsuarioId")
VALUES ($1::uuid, $2::uuid, $3::timestamptz, $4::timestamptz, 'carrera', $5::uuid)`,
		clinicaID, profesionalID, citaBase.UTC(), citaBase.Add(time.Hour).UTC(), usuarioID); err != nil {
		t.Fatalf("TX1 bloqueo: %v", err)
	}

	done := make(chan error, 1)
	go func() {
		tx2, err := db.BeginTx(ctx, nil)
		if err != nil {
			done <- err
			return
		}
		defer tx2.Rollback()
		_, err = tx2.ExecContext(ctx, `
INSERT INTO "Cita" ("clinicaId", "pacienteId", "profesionalId", "servicioId", "inicio")
VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::timestamptz)`,
			clinicaID, pacienteID, profesionalID, servicioID, citaBase.UTC())
		if err != nil {
			done <- err
			return
		}
		done <- tx2.Commit()
	}()

	deadline := time.Now().Add(2 * time.Second)
	sawAdvisory := false
	for time.Now().Before(deadline) {
		select {
		case err := <-done:
			t.Fatalf("I3: TX2 terminó con TX1 aún abierto (err=%v); la carrera no está serializada", err)
		default:
		}
		var waiting bool
		if err := db.QueryRowContext(ctx, `
SELECT EXISTS (
    SELECT 1 FROM pg_stat_activity
    WHERE pid <> pg_backend_pid()
      AND wait_event_type = 'Lock'
      AND query LIKE '%INSERT INTO "Cita"%'
)`).Scan(&waiting); err != nil {
			t.Fatalf("pg_stat_activity: %v", err)
		}
		if waiting {
			sawAdvisory = true
			break
		}
		time.Sleep(30 * time.Millisecond)
	}
	if !sawAdvisory {
		t.Fatal("I3: TX2 no quedó bloqueada por TX1; no se observó la carrera")
	}
	if err := tx1.Commit(); err != nil {
		t.Fatalf("commit TX1: %v", err)
	}
	select {
	case err := <-done:
		if err == nil || !strings.Contains(err.Error(), "La cita cae dentro de un bloqueo de agenda") {
			t.Fatalf("TX2 = %v, want error de bloqueo I3", err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("TX2 no terminó después del commit de TX1")
	}
}

func TestRF5_AcortarHorarioConCitaReservadaFuturaSeRechaza(t *testing.T) {
	db := env.OpenPostgres(t)
	clinicaID, profesionalID, servicioID, _ := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	fixtures.CitaReservada(t, db, clinicaID, profesionalID, servicioID, pacienteID, citaBase, 0)

	_, err := db.Exec(`
UPDATE "HorarioAtencion" SET "horaFin" = '10:00:00'
WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid`, clinicaID, profesionalID)
	if !IsRaiseException(err) || !strings.Contains(err.Error(), "El cambio de horario deja citas reservadas fuera del horario de atención") {
		t.Fatalf("acortar a 10:00: %v, want P0001 de citas fuera de horario", err)
	}

	if _, err := db.Exec(`
UPDATE "HorarioAtencion" SET "horaFin" = '12:00:00'
WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid`, clinicaID, profesionalID); err != nil {
		t.Fatalf("acortar a 12:00 (sigue cubriendo 10:00-10:30): %v", err)
	}
}

func TestRF6_BloqueoSolapadoSeRechaza23P01(t *testing.T) {
	db := env.OpenPostgres(t)
	clinicaID, profesionalID, _, usuarioID := fixtures.AgendaVersion(t, db)
	inicio := time.Now().Add(48 * time.Hour).UTC().Truncate(time.Hour)

	if _, err := db.Exec(`
INSERT INTO "Bloqueo" ("clinicaId", "profesionalId", "inicio", "fin", "motivo", "creadoPorUsuarioId")
VALUES ($1::uuid, $2::uuid, $3, $4, 'primero', $5::uuid)`,
		clinicaID, profesionalID, inicio, inicio.Add(time.Hour), usuarioID); err != nil {
		t.Fatalf("primer bloqueo: %v", err)
	}
	_, err := db.Exec(`
INSERT INTO "Bloqueo" ("clinicaId", "profesionalId", "inicio", "fin", "motivo", "creadoPorUsuarioId")
VALUES ($1::uuid, $2::uuid, $3, $4, 'solape', $5::uuid)`,
		clinicaID, profesionalID, inicio.Add(30*time.Minute), inicio.Add(90*time.Minute), usuarioID)
	if !IsExclusionViolation(err) {
		t.Fatalf("solape = %v, want 23P01", err)
	}
	if _, err := db.Exec(`
INSERT INTO "Bloqueo" ("clinicaId", "profesionalId", "inicio", "fin", "motivo", "creadoPorUsuarioId")
VALUES ($1::uuid, $2::uuid, $3, $4, 'adyacente', $5::uuid)`,
		clinicaID, profesionalID, inicio.Add(time.Hour), inicio.Add(2*time.Hour), usuarioID); err != nil {
		t.Fatalf("bloqueo adyacente: %v", err)
	}
}

// El seed reaplica las migraciones que no se registran solas (05-07) justo
// después del initdb de la imagen db: deben poder correr dos veces.
func TestMigraciones_05a07SeReaplicanSinError(t *testing.T) {
	db := env.OpenPostgres(t)
	for _, f := range []string{
		"05_restringir_notas_clinicas.sql",
		"06_integridad_reprogramacion.sql",
		"07_concurrencia_agenda_y_permisos_app.sql",
	} {
		sqlTxt, err := os.ReadFile(filepath.Join("..", "..", "..", "..", "db", "migrations", f))
		if err != nil {
			t.Fatalf("leer %s: %v", f, err)
		}
		if _, err := db.Exec(string(sqlTxt)); err != nil {
			t.Fatalf("reaplicar %s: %v", f, err)
		}
	}
}

// Etapa 2: las migraciones 08–11 son idempotentes como 05-07. La 09 revoca
// todo privilegio del rol; la 10 tiene que correr después para devolver
// MAINTAIN y la 11 al final para dejar los privilegios por columna: si la
// cadena se corta en la 10, el rol recupera el SELECT de tabla que la
// prueba E2-10 prohíbe.
func TestMigraciones_08a11SeReaplicanSinError(t *testing.T) {
	db := env.OpenPostgres(t)
	for _, f := range []string{
		"08_version_cita.sql",
		"09_rol_etl.sql",
		"10_rol_etl_candado.sql",
		"11_rol_etl_columnas.sql",
	} {
		sqlTxt, err := os.ReadFile(filepath.Join("..", "..", "..", "..", "db", "migrations", f))
		if err != nil {
			t.Fatalf("leer %s: %v", f, err)
		}
		if _, err := db.Exec(string(sqlTxt)); err != nil {
			t.Fatalf("reaplicar %s: %v", f, err)
		}
	}
}

func TestPermisosApp_MenorPrivilegioFunciones(t *testing.T) {
	db := env.OpenPostgres(t)
	assertExec(t, db, "medicitas_app", `app."incrementarAgendaVersion"(uuid,uuid)`, false)
	assertExec(t, db, "medicitas_app", `app."incrementarAgendaVersionPorServicio"(uuid,uuid)`, false)
	assertExec(t, db, "medicitas_profesional", `app."reprogramarCita"(uuid, uuid, timestamptz, uuid, uuid)`, false)
	assertExec(t, db, "medicitas_recepcion", `app."reprogramarCita"(uuid, uuid, timestamptz, uuid, uuid)`, true)
	assertExec(t, db, "medicitas_adm_clinica", `app."reprogramarCita"(uuid, uuid, timestamptz, uuid, uuid)`, true)
	assertExec(t, db, "medicitas_recepcion", `app.tenant_visible(uuid)`, true)
	assertExec(t, db, "medicitas_adm_clinica", `app.tenant_visible(uuid)`, true)

	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	ctx := context.Background()
	app := openAppDB(t)
	t.Cleanup(func() { app.Close() })

	withSQLRole(t, ctx, app, "medicitas_recepcion", func(tx *sql.Tx) {
		fijarTenant(t, ctx, tx, "recepcion", clinicaID)
		if _, err := tx.ExecContext(ctx, `
INSERT INTO "Cita" ("clinicaId", "pacienteId", "profesionalId", "servicioId", "inicio")
VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::timestamptz)`,
			clinicaID, pacienteID, profesionalID, servicioID, citaBase.UTC()); err != nil {
			t.Fatalf("recepcion inserta cita: %v", err)
		}
	})
	withSQLRole(t, ctx, app, "medicitas_profesional", func(tx *sql.Tx) {
		fijarTenant(t, ctx, tx, "profesional", clinicaID)
		if _, err := tx.ExecContext(ctx, `
INSERT INTO "Bloqueo" ("clinicaId", "profesionalId", "inicio", "fin", "motivo", "creadoPorUsuarioId")
VALUES ($1::uuid, $2::uuid, $3, $4, 'permiso', $5::uuid)`,
			clinicaID, profesionalID, citaBase.Add(2*time.Hour), citaBase.Add(3*time.Hour), usuarioID); err != nil {
			t.Fatalf("profesional inserta bloqueo: %v", err)
		}
	})
	withSQLRole(t, ctx, app, "medicitas_adm_clinica", func(tx *sql.Tx) {
		fijarTenant(t, ctx, tx, "adm_clinica", clinicaID)
		if _, err := tx.ExecContext(ctx, `
UPDATE "Servicio" SET "duracionMinutos" = 45
WHERE "id" = $1::uuid AND "clinicaId" = $2::uuid`, servicioID, clinicaID); err != nil {
			t.Fatalf("adm_clinica cambia duración: %v", err)
		}
	})
}

func assertExec(t *testing.T, db *sql.DB, role, signature string, want bool) {
	t.Helper()
	var got bool
	if err := db.QueryRow(`SELECT has_function_privilege($1, $2, 'EXECUTE')`, role, signature).Scan(&got); err != nil {
		t.Fatalf("privilegio %s sobre %s: %v", role, signature, err)
	}
	if got != want {
		t.Fatalf("EXECUTE %s sobre %s = %v, want %v", role, signature, got, want)
	}
}

func fijarTenant(t *testing.T, ctx context.Context, tx *sql.Tx, rol, clinicaID string) {
	t.Helper()
	if _, err := tx.ExecContext(ctx, `
SELECT set_config('app.rol', $1, true), set_config('app.clinica_id', $2, true)`, rol, clinicaID); err != nil {
		t.Fatal(err)
	}
}

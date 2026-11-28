//go:build integration

package postgres

// RF10 a nivel de motor: una cita solo pasa a 'reprogramada' si existe su cita
// nueva enlazada (citaOrigenId). La API usa app."reprogramarCita"; esta defensa
// cubre cualquier UPDATE directo que dejaría el hueco libre sin enlace (E2-8).

import (
	"testing"

	"medicitas/api/internal/testsupport/env"
)

func TestRF10_ReprogramadaSinCitaHijaSeRechaza(t *testing.T) {
	db := env.OpenPostgres(t)
	citaID, _, _, _ := citaNueva(t, db)

	_, err := db.Exec(`UPDATE "Cita" SET "estado" = 'reprogramada' WHERE "id" = $1::uuid`, citaID)
	if err == nil {
		t.Fatal("UPDATE directo a 'reprogramada' sin cita hija debía fallar")
	}
	if !IsRaiseException(err) {
		t.Fatalf("error = %v, want P0001", err)
	}

	var estado string
	if err := db.QueryRow(`SELECT "estado"::text FROM "Cita" WHERE "id" = $1::uuid`, citaID).Scan(&estado); err != nil {
		t.Fatal(err)
	}
	if estado != "reservada" {
		t.Fatalf("estado = %q, want reservada (el UPDATE debía revertirse)", estado)
	}
}

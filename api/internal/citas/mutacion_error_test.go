package citas

import (
	"errors"
	"fmt"
	"testing"

	"github.com/jackc/pgx/v5/pgconn"
)

// Etapa 1 (concurrencia): si Postgres aborta una mutación por deadlock
// (40P01) o serialización (40001), la API responde 409, no 500.
func TestCita_MutacionDeadlockEsConflicto(t *testing.T) {
	for _, codigo := range []string{"40P01", "40001"} {
		err := fmt.Errorf("insert: %w", &pgconn.PgError{Code: codigo, Message: "conflicto"})
		if got := mapCitaMutacionError(err, "crear cita"); !errors.Is(got, errCitaConflicto) {
			t.Fatalf("codigo %s: got %v, want errCitaConflicto (409)", codigo, got)
		}
	}
}

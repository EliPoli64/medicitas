package citas

import (
	"errors"
	"fmt"
	"testing"

	"github.com/jackc/pgx/v5/pgconn"
)

// I-07: el deadlock del motor se traduce a conflicto (409), no a 500.
func TestI07_DeadlockSeTraduceAConflicto(t *testing.T) {
	err := mapCitaMutacionError(&pgconn.PgError{Code: "40P01"}, "reservar cita")
	if !errors.Is(err, errCitaConflicto) {
		t.Fatalf("40P01 no se tradujo a conflicto: %v", err)
	}
	if errors.Is(mapCitaMutacionError(fmt.Errorf("otro"), "x"), errCitaConflicto) {
		t.Fatal("un error común no debe ser conflicto")
	}
}

package postgres

import (
	"errors"
	"fmt"
	"testing"

	"github.com/jackc/pgx/v5/pgconn"
)

// I-07: un deadlock o un fallo de serialización no puede terminar en 500.
func TestI07_ConflictoTransitorioSeReconoce(t *testing.T) {
	for _, codigo := range []string{"40P01", "40001"} {
		t.Run(codigo, func(t *testing.T) {
			err := fmt.Errorf("mutación: %w", &pgconn.PgError{Code: codigo})
			if !IsTransientConflict(err) {
				t.Fatalf("%s no se reconoció como conflicto transitorio", codigo)
			}
		})
	}
	if IsTransientConflict(errors.New("otro error")) {
		t.Fatal("un error común no es conflicto transitorio")
	}
}

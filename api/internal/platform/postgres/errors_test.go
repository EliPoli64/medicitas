package postgres

import (
	"fmt"
	"testing"

	"github.com/jackc/pgx/v5/pgconn"
)

// Etapa 1 (concurrencia): un deadlock (40P01) o un fallo de serialización
// (40001) es un conflicto reintentable, no un error interno.
func TestConflicto_DeadlockYSerializacionSeReconocen(t *testing.T) {
	deadlock := fmt.Errorf("insert: %w", &pgconn.PgError{Code: "40P01", Message: "deadlock detected"})
	if !IsDeadlock(deadlock) {
		t.Fatal("IsDeadlock(40P01) = false")
	}
	serializacion := fmt.Errorf("insert: %w", &pgconn.PgError{Code: "40001", Message: "could not serialize access"})
	if !IsSerializationFailure(serializacion) {
		t.Fatal("IsSerializationFailure(40001) = false")
	}
	if IsDeadlock(fmt.Errorf("otro")) || IsSerializationFailure(fmt.Errorf("otro")) {
		t.Fatal("un error sin PgError no es conflicto de concurrencia")
	}
}

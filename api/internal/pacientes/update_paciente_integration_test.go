//go:build integration

package pacientes

// m-07 (revisión crítica): PATCH /pacientes confirmaba el cambio y después
// intentaba auditar la lectura; si la bitácora fallaba, el cliente recibía
// 500 por un cambio ya aplicado. Ahora la actualización y su evento RF18 van
// en la MISMA transacción: o quedan los dos, o no queda ninguno.

import (
	"context"
	"testing"
	"time"

	"medicitas/api/internal/platform/audit"
	"medicitas/api/internal/testsupport/env"
	"medicitas/api/internal/testsupport/fixtures"
)

func TestM07_UpdatePacienteAtomicoConSuBitacora(t *testing.T) {
	db := env.OpenPostgres(t)
	clinicaID, profesionalID, _, usuarioID := fixtures.AgendaVersion(t, db)
	_, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	ctx := context.Background()

	var clinicaIdent, nombreOriginal string
	if err := db.QueryRowContext(ctx,
		`SELECT "identificador" FROM "Clinica" WHERE "id" = $1::uuid`, clinicaID,
	).Scan(&clinicaIdent); err != nil {
		t.Fatalf("identificador de la clínica: %v", err)
	}
	if err := db.QueryRowContext(ctx,
		`SELECT "nombre" FROM "Paciente" WHERE "id" = $1::uuid`, pacienteID,
	).Scan(&nombreOriginal); err != nil {
		t.Fatalf("nombre original: %v", err)
	}

	store := newPGPatientStore(db)
	nuevo := "Nombre Editado m-07"
	patch := PatientPatch{Nombre: &nuevo}

	// Falla forzada de la bitácora: "Auditoria" queda bloqueada por otra
	// conexión y el INSERT vence por contexto. Toda la transacción
	// (incluido el UPDATE) debe retroceder: nada de cambio sin rastro.
	bloqueo, err := db.Conn(ctx)
	if err != nil {
		t.Fatalf("conexión de bloqueo: %v", err)
	}
	defer bloqueo.Close()
	txBloqueo, err := bloqueo.BeginTx(ctx, nil)
	if err != nil {
		t.Fatalf("transacción de bloqueo: %v", err)
	}
	if _, err := txBloqueo.ExecContext(ctx, `LOCK TABLE "Auditoria" IN ACCESS EXCLUSIVE MODE`); err != nil {
		t.Fatalf("bloquear Auditoria: %v", err)
	}
	ctxCorto, cancelar := context.WithTimeout(ctx, 2*time.Second)
	_, err = store.UpdatePaciente(ctxCorto, clinicaIdent, pacienteID, patch,
		audit.Actor{UsuarioID: usuarioID, IdpSub: "idp-m07", RequestID: fixtures.NewUUID()})
	cancelar()
	if err := txBloqueo.Commit(); err != nil {
		t.Fatalf("soltar el bloqueo de Auditoria: %v", err)
	}
	if err == nil {
		t.Fatal("UpdatePaciente con la bitácora bloqueada salió sin error")
	}
	var nombre string
	if err := db.QueryRowContext(ctx,
		`SELECT "nombre" FROM "Paciente" WHERE "id" = $1::uuid`, pacienteID,
	).Scan(&nombre); err != nil {
		t.Fatalf("releer paciente: %v", err)
	}
	if nombre != nombreOriginal {
		t.Fatalf("el cambio se confirmó sin bitácora: nombre = %q, want %q", nombre, nombreOriginal)
	}

	// Con un actor válido quedan el cambio Y su rastro de lectura.
	actor := audit.Actor{UsuarioID: usuarioID, IdpSub: "idp-m07", RequestID: fixtures.NewUUID()}
	p, err := store.UpdatePaciente(ctx, clinicaIdent, pacienteID, patch, actor)
	if err != nil {
		t.Fatalf("UpdatePaciente válido: %v", err)
	}
	if p.Nombre != nuevo {
		t.Fatalf("nombre devuelto = %q, want %q", p.Nombre, nuevo)
	}
	var rastros int
	if err := db.QueryRowContext(ctx, `
SELECT count(*) FROM "Auditoria"
WHERE "pacienteId" = $1::uuid AND "accion" = 'lectura'
  AND "entidad" = 'contacto_paciente'
  AND "metadata"->>'origen' = 'actualizacion_paciente'`, pacienteID,
	).Scan(&rastros); err != nil {
		t.Fatalf("contar bitácora: %v", err)
	}
	if rastros != 1 {
		t.Fatalf("rastros de lectura = %d, want 1", rastros)
	}
}

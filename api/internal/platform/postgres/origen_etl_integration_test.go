//go:build integration

package postgres

// Garantías del OLTP de las que depende la extracción de Etapa 2 (E2-1, E2-2,
// E2-8). Documentan lo que la base ya cumple y fijan la regla de desempate del
// corte incremental. No prueban el pipeline: prueban su fuente.

import (
	"context"
	"database/sql"
	"testing"
	"time"

	"medicitas/api/internal/testsupport/env"
	"medicitas/api/internal/testsupport/fixtures"
)

// citaNueva crea una clínica completa con una cita reservada y devuelve sus ids.
func citaNueva(t *testing.T, db *sql.DB) (citaID, clinicaID, usuarioID string, citaBase time.Time) {
	t.Helper()
	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	citaID = fixtures.CitaReservada(t, db, clinicaID, profesionalID, servicioID, pacienteID, citaBase, 0)
	return citaID, clinicaID, usuarioID, citaBase
}

const cancelarSQL = `
UPDATE "Cita" SET "estado" = 'cancelada', "canceladaEn" = now(),
       "canceladaPorUsuarioId" = $2::uuid, "motivoCancelacion" = 'prueba E2'
WHERE "id" = $1::uuid`

func marcas(t *testing.T, db *sql.DB, citaID string) (creado, actualizado time.Time) {
	t.Helper()
	err := db.QueryRow(`SELECT "creadoEn", "actualizadoEn" FROM "Cita" WHERE "id" = $1::uuid`, citaID).
		Scan(&creado, &actualizado)
	if err != nil {
		t.Fatalf("leer marcas de %s: %v", citaID, err)
	}
	return creado, actualizado
}

// E2-1: cada cambio de la cita mueve actualizadoEn; creadoEn no cambia.
func TestE2_1_ActualizadoEnAvanzaConCadaCambio(t *testing.T) {
	db := env.OpenPostgres(t)
	ctx := context.Background()
	citaID, _, usuarioID, _ := citaNueva(t, db)

	creado0, act0 := marcas(t, db, citaID)
	time.Sleep(20 * time.Millisecond)
	fixtures.MustExec(ctx, t, db, cancelarSQL, citaID, usuarioID)
	creado1, act1 := marcas(t, db, citaID)

	if !act1.After(act0) {
		t.Fatalf("actualizadoEn no avanzó: antes=%s después=%s", act0, act1)
	}
	if !creado1.Equal(creado0) {
		t.Fatalf("creadoEn cambió: antes=%s después=%s", creado0, creado1)
	}
}

func versionDe(t *testing.T, db *sql.DB, citaID string) int64 {
	t.Helper()
	var v int64
	if err := db.QueryRow(`SELECT "version" FROM "Cita" WHERE "id" = $1::uuid`, citaID).Scan(&v); err != nil {
		t.Fatalf("leer versión de %s: %v", citaID, err)
	}
	return v
}

// E2-1: la versión la mantiene el motor en la misma transacción. Nace en 1,
// sube en cada cambio del estado y la cita hija de una reprogramación empieza
// su propio ciclo en 1: la versión es de la cita, no de la familia.
func TestE2_1_VersionAvanzaConCadaCambio(t *testing.T) {
	db := env.OpenPostgres(t)
	ctx := context.Background()
	citaID, clinicaID, usuarioID, citaBase := citaNueva(t, db)

	if v := versionDe(t, db, citaID); v != 1 {
		t.Fatalf("versión inicial = %d, want 1", v)
	}

	var nuevaID string
	if err := db.QueryRow(`SELECT app."reprogramarCita"($1::uuid, $2::uuid, $3::timestamptz)::text`,
		citaID, clinicaID, citaBase.Add(60*time.Minute).UTC()).Scan(&nuevaID); err != nil {
		t.Fatalf("reprogramar: %v", err)
	}
	if v := versionDe(t, db, citaID); v != 2 {
		t.Fatalf("versión de la original tras reprogramar = %d, want 2", v)
	}
	if v := versionDe(t, db, nuevaID); v != 1 {
		t.Fatalf("versión de la cita hija = %d, want 1", v)
	}

	fixtures.MustExec(ctx, t, db, cancelarSQL, nuevaID, usuarioID)
	if v := versionDe(t, db, nuevaID); v != 2 {
		t.Fatalf("versión de la cita hija tras cancelar = %d, want 2", v)
	}
}

// E2-1: la columna no acepta valores arbitrarios; el motor la fija.
func TestE2_1_VersionNoSeInventaAlInsertar(t *testing.T) {
	db := env.OpenPostgres(t)
	ctx := context.Background()
	clinicaID, profesionalID, servicioID, _ := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	citaID := fixtures.NewUUID()

	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Cita" ("id", "clinicaId", "pacienteId", "profesionalId", "servicioId",
		                     "inicio", "duracionMinutos", "fin", "estado", "version")
		 VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::uuid,
		         $6::timestamptz, 30, $6::timestamptz + interval '30 minutes', 'reservada', 99)`,
		citaID, clinicaID, pacienteID, profesionalID, servicioID, citaBase.UTC())
	if v := versionDe(t, db, citaID); v != 1 {
		t.Fatalf("versión insertada = %d, want 1 (la fija el trigger)", v)
	}
}

// E2-1 / E2-10: la cuenta de extracción lee solo lo analítico. Ni pacientes,
// ni contactos, ni notas, ni usuarios; y no es superusuario.
func TestE2_10_RolEtlLeeSoloLoAnalitico(t *testing.T) {
	db := env.OpenPostgres(t)
	var super, crearRol bool
	if err := db.QueryRow(`SELECT rolsuper, rolcreaterole FROM pg_roles WHERE rolname = 'medicitas_etl'`).
		Scan(&super, &crearRol); err != nil {
		t.Fatalf("rol medicitas_etl: %v", err)
	}
	if super || crearRol {
		t.Fatalf("medicitas_etl es superusuario=%v o createrole=%v", super, crearRol)
	}

	permite := func(tabla string) bool {
		t.Helper()
		var puede bool
		if err := db.QueryRow(`SELECT has_table_privilege('medicitas_etl', $1, 'SELECT')`, tabla).Scan(&puede); err != nil {
			t.Fatalf("%s: %v", tabla, err)
		}
		return puede
	}
	permiteAlgunaColumna := func(tabla string) bool {
		t.Helper()
		var puede bool
		if err := db.QueryRow(`SELECT has_any_column_privilege('medicitas_etl', $1, 'SELECT')`, tabla).Scan(&puede); err != nil {
			t.Fatalf("%s: %v", tabla, err)
		}
		return puede
	}
	puedeColumna := func(tabla, columna string) bool {
		t.Helper()
		var puede bool
		if err := db.QueryRow(`SELECT has_column_privilege('medicitas_etl', $1, $2, 'SELECT')`, tabla, columna).Scan(&puede); err != nil {
			t.Fatalf("%s.%s: %v", tabla, columna, err)
		}
		return puede
	}
	for _, t2 := range []string{`"Cita"`, `"Clinica"`, `"Profesional"`, `"Servicio"`, `"Especialidad"`} {
		if !permiteAlgunaColumna(t2) {
			t.Errorf("medicitas_etl no puede leer columnas de %s", t2)
		}
	}
	for _, t2 := range []string{`"Paciente"`, `"ContactoPaciente"`, `"NotaClinica"`, `"Usuario"`, `"Auditoria"`} {
		if permite(t2) {
			t.Errorf("medicitas_etl puede leer %s", t2)
		}
	}
	// E2-10: el contrato E0-1 no copia estas columnas y la credencial tampoco
	// debe poder leerlas. El SELECT de tabla quedó revocado por la migración 11.
	for _, columna := range []string{"pacienteId", "canceladaPorUsuarioId", "motivoCancelacion", "duracionMinutos"} {
		if puedeColumna(`"Cita"`, columna) {
			t.Errorf(`medicitas_etl puede leer "Cita".%s`, columna)
		}
	}
	for _, columna := range []string{"id", "clinicaId", "profesionalId", "servicioId", "creadoEn", "inicio", "fin", "estado", "citaOrigenId", "version", "actualizadoEn"} {
		if !puedeColumna(`"Cita"`, columna) {
			t.Errorf(`medicitas_etl no puede leer "Cita".%s`, columna)
		}
	}
	if permite(`"Cita"`) {
		t.Error(`medicitas_etl conserva SELECT de tabla sobre "Cita"`)
	}
	if puedeColumna(`"Profesional"`, "usuarioId") {
		t.Error(`medicitas_etl puede leer "Profesional"."usuarioId"`)
	}

	// PostgreSQL 18: LOCK SHARE exige MAINTAIN, UPDATE, DELETE o TRUNCATE.
	// MAINTAIN es el menor y no abre escritura. REFERENCES no alcanza.
	sobreCita := func(priv string) bool {
		t.Helper()
		var puede bool
		if err := db.QueryRow(`SELECT has_table_privilege('medicitas_etl', '"Cita"', $1)`, priv).Scan(&puede); err != nil {
			t.Fatalf("Cita %s: %v", priv, err)
		}
		return puede
	}
	if !sobreCita("MAINTAIN") {
		t.Error(`medicitas_etl no tiene MAINTAIN sobre "Cita"`)
	}
	if sobreCita("REFERENCES") {
		t.Error(`medicitas_etl tiene REFERENCES sobre "Cita"`)
	}
	for _, priv := range []string{"INSERT", "UPDATE", "DELETE"} {
		if sobreCita(priv) {
			t.Errorf("medicitas_etl puede %s sobre Cita", priv)
		}
	}
}

// E2-1 / E2-8: reprogramar deja la original en 'reprogramada' y crea otra cita
// enlazada, con su propio creadoEn, todo en la misma transacción. Ambas filas
// comparten marca de tiempo: por eso el corte necesita desempatar por id.
func TestE2_8_ReprogramarCreaCitaEnlazadaEnUnaTransaccion(t *testing.T) {
	db := env.OpenPostgres(t)
	citaID, clinicaID, _, citaBase := citaNueva(t, db)

	var nuevaID string
	err := db.QueryRow(`SELECT app."reprogramarCita"($1::uuid, $2::uuid, $3::timestamptz)::text`,
		citaID, clinicaID, citaBase.Add(60*time.Minute).UTC()).Scan(&nuevaID)
	if err != nil {
		t.Fatalf("reprogramar: %v", err)
	}

	var estadoOrigen, estadoNueva string
	var origenDeNueva sql.NullString
	var creadoNueva, actualizadoOrigen time.Time
	if err := db.QueryRow(`SELECT "estado"::text, "actualizadoEn" FROM "Cita" WHERE "id" = $1::uuid`, citaID).
		Scan(&estadoOrigen, &actualizadoOrigen); err != nil {
		t.Fatal(err)
	}
	if err := db.QueryRow(`SELECT "estado"::text, "citaOrigenId"::text, "creadoEn" FROM "Cita" WHERE "id" = $1::uuid`, nuevaID).
		Scan(&estadoNueva, &origenDeNueva, &creadoNueva); err != nil {
		t.Fatal(err)
	}

	if estadoOrigen != "reprogramada" {
		t.Fatalf("original = %q, want reprogramada", estadoOrigen)
	}
	if estadoNueva != "reservada" {
		t.Fatalf("nueva = %q, want reservada", estadoNueva)
	}
	if !origenDeNueva.Valid || origenDeNueva.String != citaID {
		t.Fatalf("citaOrigenId = %v, want %s", origenDeNueva, citaID)
	}
	if nuevaID == citaID {
		t.Fatal("la reprogramación reutilizó el id: debe ser otra cita")
	}
	if !actualizadoOrigen.Equal(creadoNueva) {
		t.Fatalf("una transacción, una marca: original.actualizadoEn=%s nueva.creadoEn=%s", actualizadoOrigen, creadoNueva)
	}
}

// E2-2: la marca es la del inicio de la transacción, no la del COMMIT. Una
// transacción lenta confirma después de otra posterior y queda con marca menor:
// avanzar el punto de control al máximo actualizadoEn la perdería. El corte
// tiene que pausar escrituras (o esperar a que terminen) antes de leer.
func TestE2_2_ConfirmacionTardiaQuedaPorDebajoDelMaximo(t *testing.T) {
	db := env.OpenPostgres(t)
	ctx := context.Background()
	cita1, _, usuario1, _ := citaNueva(t, db) // clínicas distintas: no comparten la fila de AgendaVersion
	cita2, _, usuario2, _ := citaNueva(t, db)

	lenta, err := db.BeginTx(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer lenta.Rollback() //nolint:errcheck
	if _, err := lenta.ExecContext(ctx, cancelarSQL, cita1, usuario1); err != nil {
		t.Fatalf("cancelar en transacción lenta: %v", err)
	}
	time.Sleep(20 * time.Millisecond)
	fixtures.MustExec(ctx, t, db, cancelarSQL, cita2, usuario2) // rápida: confirma primero

	var estado1 string
	if err := db.QueryRow(`SELECT "estado"::text FROM "Cita" WHERE "id" = $1::uuid`, cita1).Scan(&estado1); err != nil {
		t.Fatal(err)
	}
	if estado1 != "reservada" {
		t.Fatalf("la transacción lenta aún no confirmó, pero otra sesión vio %q", estado1)
	}
	_, marcaMaxima := marcas(t, db, cita2) // el punto de control "ingenuo" quedaría aquí

	if err := lenta.Commit(); err != nil {
		t.Fatal(err)
	}
	_, marcaLenta := marcas(t, db, cita1)
	if !marcaLenta.Before(marcaMaxima) {
		t.Fatalf("la confirmación tardía debía quedar por debajo del máximo: lenta=%s máximo=%s", marcaLenta, marcaMaxima)
	}
	var perdidas int
	if err := db.QueryRow(`SELECT count(*) FROM "Cita" WHERE "id" = $1::uuid AND "actualizadoEn" > $2`, cita1, marcaMaxima).
		Scan(&perdidas); err != nil {
		t.Fatal(err)
	}
	if perdidas != 0 {
		t.Fatalf("`actualizadoEn > máximo` sí vería la cita tardía; la prueba no demuestra el hueco")
	}
}

// E2-1: no hay borrado físico de citas. Ningún perfil de la aplicación puede
// hacer DELETE; las cancelaciones y reprogramaciones son estados.
func TestE2_1_NingunPerfilDeLaAppBorraCitas(t *testing.T) {
	db := env.OpenPostgres(t)
	for _, rol := range []string{"medicitas_app", "medicitas_recepcion", "medicitas_adm_clinica", "medicitas_profesional"} {
		var puede bool
		if err := db.QueryRow(`SELECT has_table_privilege($1, '"Cita"', 'DELETE')`, rol).Scan(&puede); err != nil {
			t.Fatalf("%s: %v", rol, err)
		}
		if puede {
			t.Errorf("%s puede borrar citas", rol)
		}
	}
}

//go:build integration

package postgres

// Compara las dos estrategias de tenancy sobre la misma consulta:
// la columna filtrada a mano (superusuario, sin RLS efectivo) y RLS
// (medicitas_app, GUC de la clínica). También comprueba que la API,
// ya entrando como medicitas_app, sigue resolviendo al usuario y no
// entrega la otra clínica aunque el query pida clinicaId=sur.

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"net/http"
	"testing"
	"time"
	"github.com/jackc/pgx/v5/pgconn"
	"medicitas/api/internal/testsupport/env"
	apitest "medicitas/api/internal/testsupport/api"
	"medicitas/api/internal/testsupport/fixtures"
)

func TestIntegrationRLS(t *testing.T) {
	ctx := context.Background()
	super := env.OpenPostgres(t)
	t.Cleanup(func() { super.Close() })
	app := openAppDB(t)
	t.Cleanup(func() { app.Close() })

	norte := fixtures.NewUUID()
	sur := fixtures.NewUUID()
	suf := time.Now().UnixNano()
	fixtures.MustExec(ctx, t, super, `
INSERT INTO "Clinica" ("id", "identificador", "nombre")
VALUES ($1::uuid, $2, 'RLS norte'), ($3::uuid, $4, 'RLS sur')`,
		norte, fmt.Sprintf("rls-norte-%d", suf), sur, fmt.Sprintf("rls-sur-%d", suf))
	fixtures.MustExec(ctx, t, super, `
INSERT INTO "Paciente" ("clinicaId", "identificacion", "nombre", "fechaNacimiento")
VALUES ($1::uuid, $2, 'Paciente norte', '1990-01-01'),
       ($3::uuid, $4, 'Paciente sur', '1991-02-02')`,
		norte, fmt.Sprintf("rn-%d", suf), sur, fmt.Sprintf("rs-%d", suf))
	t.Cleanup(func() {
		_, _ = super.Exec(`DELETE FROM "Paciente" WHERE "clinicaId" IN ($1::uuid, $2::uuid)`, norte, sur)
		_, _ = super.Exec(`DELETE FROM "Clinica" WHERE "id" IN ($1::uuid, $2::uuid)`, norte, sur)
	})

	const misma = `SELECT count(*) FROM "Paciente" WHERE "clinicaId" = $1::uuid`

	if n := scanAs(t, ctx, app, "recepcion", norte, misma, sur); n != 0 {
		t.Fatalf("RLS dejó ver %d pacientes de sur con la clínica norte", n)
	}
	if n := scanAs(t, ctx, super, "", "", misma, sur); n != 1 {
		t.Fatalf("superusuario (sin RLS efectivo) = %d, want 1", n)
	}
	if n := scanAs(t, ctx, app, "recepcion", norte, misma, norte); n != 1 {
		t.Fatalf("RLS norte = %d, want 1", n)
	}
	// Perfil de recepción, pero sin GUC: RLS cierra en vacío (el LOGIN ya no lee "Paciente").
	if n := scanAs(t, ctx, app, "recepcion", "", `SELECT count(*) FROM "Paciente"`); n != 0 {
		t.Fatalf("sin GUC se vieron %d pacientes; RLS debe cerrar en vacío", n)
	}
	if n := scanAs(t, ctx, app, "adm_plataforma", "", `SELECT count(*) FROM "Clinica"`); n < 2 {
		t.Fatalf("adm_plataforma vio %d clínicas, want al menos 2", n)
	}

	var insertErr error
	withSQLRole(t, ctx, app, "medicitas_recepcion", func(tx *sql.Tx) {
		if _, err := tx.ExecContext(ctx, `
SELECT set_config('app.rol', 'recepcion', true),
       set_config('app.clinica_id', $1, true)`, norte); err != nil {
			t.Fatal(err)
		}
		if _, err := tx.ExecContext(ctx, `
INSERT INTO "Paciente" ("clinicaId", "identificacion", "nombre", "fechaNacimiento")
VALUES ($1::uuid, $2, 'Propio', '1992-03-03')`, norte, fmt.Sprintf("propio-%d", suf)); err != nil {
			t.Fatalf("INSERT en la clínica propia: %v", err)
		}
		_, insertErr = tx.ExecContext(ctx, `
INSERT INTO "Paciente" ("clinicaId", "identificacion", "nombre", "fechaNacimiento")
VALUES ($1::uuid, $2, 'Fuga', '1992-03-03')`, sur, fmt.Sprintf("fuga-%d", suf))
	})
	var pgErr *pgconn.PgError
	if !errors.As(insertErr, &pgErr) || pgErr.Code != "42501" {
		t.Fatalf("INSERT en otra clínica: %v, want 42501", insertErr)
	}

	rlsDur := timeSameCount(t, app, misma, norte, "recepcion", norte)
	superDur := timeSameCount(t, super, misma, norte, "", "")
	t.Logf("RLS_MEDICION rls=%s superusuario=%s", rlsDur, superDur)

	apiBase := env.Or("API_BASE", "http://localhost:8080")
	tokenURL := env.Or("KC_TOKEN_URL", "http://localhost:6767/realms/medicitas/protocol/openid-connect/token")
	client := &http.Client{Timeout: 10 * time.Second}
	apitest.WaitReady(t, client, apiBase+"/ready")
	tok := apitest.FetchToken(t, client, tokenURL, env.Or("SMOKE_USER", "recep-norte"), env.Or("SMOKE_PASS", "recep123"))
	me := apitest.GetJSON(t, client, apiBase+"/me", tok)
	if me["clinicaIdentificador"] != "clinica-norte" {
		t.Fatalf("/me clinica=%v", me["clinicaIdentificador"])
	}
	pac := apitest.GetJSON(t, client, apiBase+"/pacientes?clinicaId=clinica-sur", tok)
	if pac["clinicaIdentificador"] != "clinica-norte" {
		t.Fatalf("I5 clinica=%v", pac["clinicaIdentificador"])
	}
	lista, ok := pac["pacientes"].([]any)
	if !ok || len(lista) == 0 {
		t.Fatalf("la API no vio pacientes de su clínica: %v", pac)
	}
}

func openAppDB(t *testing.T) *sql.DB {
	t.Helper()
	host := env.Or("DB_HOST", "localhost")
	port := env.Or("DB_PORT", "5432")
	user := env.Or("APP_DB_USER", "medicitas_app")
	pass := env.Or("APP_DB_PASSWORD", "medicitas_app")
	name := env.Or("DB_NAME", env.Or("POSTGRES_DB", "medicitas"))
	conn, err := sql.Open("pgx", env.PostgresDSN(user, pass, host, port, name))
	if err != nil {
		t.Fatalf("abrir medicitas_app: %v", err)
	}
	if err := conn.Ping(); err != nil {
		conn.Close()
		t.Fatalf("ping medicitas_app (¿migración 03_rls?): %v", err)
	}
	return conn
}

// scanAs ejecuta la consulta dentro de una transacción con el GUC local.
// rol y clinica vacíos dejan la sesión sin tenant (fallo cerrado).
func scanAs(t *testing.T, ctx context.Context, db *sql.DB, rol, clinica, query string, args ...any) int {
	t.Helper()
	var n int
	role, _ := SQLRoleForCodigo(rol)
	withSQLRole(t, ctx, db, role, func(tx *sql.Tx) {
		if _, err := tx.ExecContext(ctx, `
SELECT set_config('app.rol', $1, true),
       set_config('app.clinica_id', $2, true)`, rol, clinica); err != nil {
			t.Fatal(err)
		}
		if err := tx.QueryRowContext(ctx, query, args...).Scan(&n); err != nil {
			t.Fatalf("%s: %v", query, err)
		}
	})
	return n
}

// withSQLRole fija el perfil en la conexión (protocolo simple) y abre una
// transacción que el caller no confirma: al salir se revierte.
func withSQLRole(t *testing.T, ctx context.Context, db *sql.DB, role string, fn func(tx *sql.Tx)) {
	t.Helper()
	conn, err := db.Conn(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	if role != "" {
		if err := ExecSimple(ctx, conn, "SET ROLE "+role); err != nil {
			t.Fatal(err)
		}
		defer func() { _ = ExecSimple(context.Background(), conn, "RESET ROLE") }()
	}
	tx, err := conn.BeginTx(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback()
	fn(tx)
}

func TestIntegrationPerfilesSQL(t *testing.T) {
	ctx := context.Background()
	app := openAppDB(t)
	t.Cleanup(func() { app.Close() })

	assert42501(t, ctx, app, "medicitas_recepcion", `
INSERT INTO "Servicio" ("clinicaId", "nombre", "duracionMinutos", "especialidadId")
VALUES (gen_random_uuid(), 'no', 30, gen_random_uuid())`)
	assert42501(t, ctx, app, "medicitas_profesional", `SELECT count(*) FROM "Auditoria"`)
	assert42501(t, ctx, app, "medicitas_recepcion", `DELETE FROM "Auditoria"`)
	assert42501(t, ctx, app, "medicitas_adm_clinica", `DELETE FROM "Auditoria"`)
	assert42501(t, ctx, app, "medicitas_adm_plataforma", `SELECT count(*) FROM "Paciente"`)

	withSQLRole(t, ctx, app, "medicitas_adm_clinica", func(tx *sql.Tx) {
		if _, err := tx.ExecContext(ctx, `SELECT count(*) FROM "Auditoria"`); err != nil {
			t.Fatalf("adm_clinica debe poder leer la bitácora: %v", err)
		}
	})
}

func assert42501(t *testing.T, ctx context.Context, db *sql.DB, role, query string) {
	t.Helper()
	var err error
	withSQLRole(t, ctx, db, role, func(tx *sql.Tx) {
		_, err = tx.ExecContext(ctx, query)
	})
	var pgErr *pgconn.PgError
	if !errors.As(err, &pgErr) || pgErr.Code != "42501" {
		t.Fatalf("%s como %s: %v, want 42501", query, role, err)
	}
}

func timeSameCount(t *testing.T, db *sql.DB, query, clinicaID, rol, gucClinica string) time.Duration {
	t.Helper()
	ctx := context.Background()
	start := time.Now()
	for i := 0; i < 100; i++ {
		if n := scanAs(t, ctx, db, rol, gucClinica, query, clinicaID); n != 1 {
			t.Fatalf("medición: count=%d want 1", n)
		}
	}
	return time.Since(start)
}

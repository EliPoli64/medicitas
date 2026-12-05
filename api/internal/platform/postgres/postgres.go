// Package postgres centraliza el acceso a PostgreSQL para toda la API:
// pool de conexiones, transacciones, sesión RLS y traducción de errores de
// la variante pgx.
//
// Ningún módulo de dominio abre conexiones por su cuenta: los stores reciben
// el *sql.DB por constructor y usan las funciones de este paquete para elegir
// la conexión de la petición (la que ya tiene app.clinica_id y app.rol) o el
// pool como fallback.
package postgres

import (
	"context"
	"database/sql"
	"database/sql/driver"
	"fmt"
	"os"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/stdlib" // driver "pgx" para database/sql

	"medicitas/api/internal/platform/rlsctx"
)

var (
	db           *sql.DB
	dbMaxRetries = 15
	dbRetryDelay = 2 * time.Second
	dbDriver     = "pgx"
)

// SetDB fija el pool global de la API. Lo llama el arranque (cmd/server).
func SetDB(database *sql.DB) { db = database }

// DB devuelve el pool global (nil antes del arranque).
func DB() *sql.DB { return db }

// URL arma la DSN con las variables de entorno del compose.
func URL() string {
	host := os.Getenv("DB_HOST")
	if host == "" {
		host = "db"
	}
	port := os.Getenv("DB_PORT")
	if port == "" {
		port = "5432"
	}
	user := os.Getenv("DB_USER")
	if user == "" {
		user = os.Getenv("POSTGRES_USER")
	}
	pass := os.Getenv("DB_PASSWORD")
	if pass == "" {
		pass = os.Getenv("POSTGRES_PASSWORD")
	}
	name := os.Getenv("DB_NAME")
	if name == "" {
		name = os.Getenv("POSTGRES_DB")
	}
	return fmt.Sprintf("postgres://%s:%s@%s:%s/%s", user, pass, host, port, name)
}

// Open abre el pool y espera a que Postgres responda (reintentos con espera).
func Open() error {
	var err error
	db, err = sql.Open(dbDriver, URL())
	if err != nil {
		return err
	}
	db.SetMaxOpenConns(10)
	db.SetConnMaxLifetime(5 * time.Minute)
	for i := 0; i < dbMaxRetries; i++ {
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		err = db.PingContext(ctx)
		cancel()
		if err == nil {
			return nil
		}
		time.Sleep(dbRetryDelay)
	}
	return err
}

// pingFn es sobreescribible en tests (sin Postgres real).
var pingFn = func(ctx context.Context) error {
	if db == nil {
		return fmt.Errorf("base de datos no inicializada")
	}
	return db.PingContext(ctx)
}

// Ping comprueba que Postgres responde. /ready lo usa como sonda.
func Ping(ctx context.Context) error { return pingFn(ctx) }

// SetPingFunc sustituye la sonda de ping y devuelve la función de restauración
// (uso exclusivo de tests).
func SetPingFunc(fn func(context.Context) error) (restore func()) {
	prev := pingFn
	pingFn = fn
	return func() { pingFn = prev }
}

// Queryer elige la conexión de la petición (variables RLS ya fijadas) o el pool.
func Queryer(ctx context.Context, database *sql.DB) rlsctx.Queryer {
	return rlsctx.Pick(ctx, database)
}

// Begin abre la transacción en la conexión de la petición cuando existe, para
// que set_config de sesión siga visible dentro del BEGIN.
func Begin(ctx context.Context, database *sql.DB) (*sql.Tx, error) {
	if conn := rlsctx.Conn(ctx); conn != nil {
		return conn.BeginTx(ctx, nil)
	}
	return database.BeginTx(ctx, nil)
}

// ExecSimple corre una orden de sesión (SET ROLE, RESET ROLE). pgx prepara
// las sentencias del protocolo extendido y PostgreSQL no admite SET ahí.
func ExecSimple(ctx context.Context, conn *sql.Conn, query string) error {
	return conn.Raw(func(driverConn any) error {
		stdConn, ok := driverConn.(*stdlib.Conn)
		if !ok {
			return fmt.Errorf("conexión de base de datos inesperada")
		}
		_, err := stdConn.Conn().Exec(ctx, query, pgx.QueryExecModeSimpleProtocol)
		return err
	})
}

// BindRLS fija app.idp_sub en una conexión dedicada y la deja en el contexto
// devuelto. El resto de la petición (lookup del usuario, stores, auditoría)
// usa esa misma conexión. Al terminar se limpian las variables antes de
// devolverla al pool.
//
// set_config(..., false) es de sesión, no SET LOCAL. Cada store hace COMMIT de
// su propio hecho (y después invalida Redis). Un SET LOCAL moriría en ese
// COMMIT y la siguiente sentencia de la misma petición quedaría sin clínica.
func BindRLS(ctx context.Context, database *sql.DB, idpSub string) (context.Context, func(), error) {
	if database == nil {
		return ctx, func() {}, nil
	}
	conn, err := database.Conn(ctx)
	if err != nil {
		return ctx, nil, err
	}
	if _, err := conn.ExecContext(ctx, `
SELECT set_config('app.idp_sub', $1, false),
       set_config('app.clinica_id', '', false),
       set_config('app.rol', '', false)`, idpSub); err != nil {
		conn.Close()
		return ctx, nil, err
	}
	newCtx := rlsctx.WithConn(ctx, conn)
	return newCtx, func() { releaseConn(conn) }, nil
}

// releaseConn limpia las variables de sesión y devuelve la conexión al pool.
// Si no puede limpiarla, la descarta (driver.ErrBadConn) para no arrastrar la
// clínica anterior a otra petición.
func releaseConn(conn *sql.Conn) {
	resetCtx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	// RESET ROLE antes de limpiar GUCs: la conexión vuelve a medicitas_app.
	if err := ExecSimple(resetCtx, conn, `RESET ROLE`); err != nil {
		_ = conn.Raw(func(any) error { return driver.ErrBadConn })
		conn.Close()
		return
	}
	if _, err := conn.ExecContext(resetCtx, `
SELECT set_config('app.idp_sub', '', false),
       set_config('app.clinica_id', '', false),
       set_config('app.rol', '', false)`); err != nil {
		// No devolver al pool una conexión que todavía lleva la clínica anterior.
		_ = conn.Raw(func(any) error { return driver.ErrBadConn })
	}
	conn.Close()
}

// SQLRoleForCodigo traduce el código de "Rol" al perfil NOLOGIN de
// 04_db_roles_matrix.sql. El nombre SQL sale de esta tabla, nunca del request.
func SQLRoleForCodigo(codigo string) (string, bool) {
	switch codigo {
	case "recepcion":
		return "medicitas_recepcion", true
	case "profesional":
		return "medicitas_profesional", true
	case "adm_clinica":
		return "medicitas_adm_clinica", true
	case "adm_plataforma":
		return "medicitas_adm_plataforma", true
	default:
		return "", false
	}
}

// ApplyTenantGUC publica la clínica y el rol de dominio en la misma conexión
// y baja el privilegio con SET ROLE. adm_plataforma deja app.clinica_id
// vacío: la política lo deja ver todo lo que su perfil SQL puede leer.
func ApplyTenantGUC(ctx context.Context, clinicaID *string, rolCodigo string) error {
	conn := rlsctx.Conn(ctx)
	if conn == nil {
		return nil
	}
	clinica := ""
	if clinicaID != nil {
		clinica = *clinicaID
	}
	if _, err := conn.ExecContext(ctx, `
SELECT set_config('app.clinica_id', $1, false),
       set_config('app.rol', $2, false)`, clinica, rolCodigo); err != nil {
		return err
	}
	sqlRole, ok := SQLRoleForCodigo(rolCodigo)
	if !ok {
		return fmt.Errorf("rol de dominio sin perfil SQL: %s", rolCodigo)
	}
	// sqlRole es una constante del mapa, no input del cliente.
	return ExecSimple(ctx, conn, "SET ROLE "+sqlRole)
}

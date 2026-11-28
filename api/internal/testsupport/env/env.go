// Package env reúne los helpers de entorno y de conexión que comparten las
// pruebas de integración: lectura de variables con valor por defecto y
// apertura de PostgreSQL.
//
// No importa ningún módulo de dominio.
package env

import (
	"database/sql"
	"fmt"
	"os"
	"testing"

	_ "github.com/jackc/pgx/v5/stdlib" // driver "pgx"
)

// Or devuelve la variable de entorno o el valor por defecto.
func Or(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

// PostgresDSN arma la DSN de PostgreSQL.
func PostgresDSN(user, pass, host, port, name string) string {
	return fmt.Sprintf("postgres://%s:%s@%s:%s/%s?sslmode=disable", user, pass, host, port, name)
}

// OpenPostgres abre una conexión a PostgreSQL con las variables del entorno
// (DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME) y sus valores por defecto.
func OpenPostgres(t testing.TB) *sql.DB {
	t.Helper()

	host := Or("DB_HOST", "localhost")
	port := Or("DB_PORT", "5432")
	user := Or("DB_USER", Or("POSTGRES_USER", "medicitas"))
	pass := Or("DB_PASSWORD", Or("POSTGRES_PASSWORD", "cambiar_en_local"))
	name := Or("DB_NAME", Or("POSTGRES_DB", "medicitas"))

	conn, err := sql.Open("pgx", PostgresDSN(user, pass, host, port, name))
	if err != nil {
		t.Fatalf("abrir postgres: %v", err)
	}
	if err := conn.Ping(); err != nil {
		t.Fatalf("conexión a postgres: %v", err)
	}
	t.Cleanup(func() { _ = conn.Close() })
	return conn
}

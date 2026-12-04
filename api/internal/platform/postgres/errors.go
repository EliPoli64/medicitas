package postgres

// Traducción de errores de PostgreSQL (SQLSTATE) a decisiones de la API:
// 400/409 en vez de 500. Vive en la plataforma porque varios dominios
// (catálogo, agenda, citas, pacientes) interpretan las mismas restricciones.

import (
	"errors"

	"github.com/jackc/pgx/v5/pgconn"
)

// IsUniqueViolation reconoce la violación de la restricción nombrada.
func IsUniqueViolation(err error, constraint string) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23505" && pgErr.ConstraintName == constraint
}

// IsForeignKeyViolation / IsNotNullViolation / IsCheckViolation reconocen las
// violaciones de integridad que la API traduce a 400/409 en vez de 500.
func IsForeignKeyViolation(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23503"
}

// IsNotNullViolation reconoce la violación de NOT NULL (23502).
func IsNotNullViolation(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23502"
}

// IsCheckViolation reconoce la violación de un CHECK (23514).
func IsCheckViolation(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23514"
}

// IsExclusionViolation reconoce EXCLUDE (p. ej. HorarioAtencionSinSolape) → SQLSTATE 23P01.
func IsExclusionViolation(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23P01"
}

// IsDeadlock reconoce el deadlock detectado por Postgres (40P01): dos
// transacciones se esperaron en círculo y el motor abortó una. Es un
// conflicto de concurrencia reintentable, no un fallo interno.
func IsDeadlock(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "40P01"
}

// IsSerializationFailure reconoce el fallo de serialización (40001), el
// equivalente a 40P01 bajo aislamiento serializable.
func IsSerializationFailure(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "40001"
}

// IsRaiseException reconoce los RAISE EXCEPTION de los triggers de negocio
// (p. ej. validarRolProfesional), que Postgres reporta con SQLSTATE P0001.
func IsRaiseException(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "P0001"
}

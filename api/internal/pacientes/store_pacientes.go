package pacientes

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"

	"medicitas/api/internal/platform/audit"
	"medicitas/api/internal/platform/postgres"
)

// NewPGPatientStore construye el store sobre PostgreSQL.
func NewPGPatientStore(database *sql.DB) PatientStore {
	return newPGPatientStore(database)
}

// SetPatientStore inyecta el store del módulo (arranque o tests).
func SetPatientStore(s PatientStore) { patientStore = s }

// CurrentPatientStore devuelve el store activo (nil si no hay).
func CurrentPatientStore() PatientStore { return patientStore }

type pgPatientStore struct {
	db *sql.DB
}

func newPGPatientStore(database *sql.DB) *pgPatientStore {
	return &pgPatientStore{db: database}
}

func (s *pgPatientStore) ListActiveByClinicaIdentificador(ctx context.Context, clinicaIdentificador string) ([]Patient, error) {
	const q = `
SELECT p."id"::text, p."identificacion", p."nombre",
       p."fechaNacimiento"::text, p."activo"
FROM "Paciente" p
JOIN "Clinica" c ON c."id" = p."clinicaId"
WHERE c."identificador" = $1
  AND p."activo" = true
ORDER BY p."nombre"`

	rows, err := postgres.Queryer(ctx, s.db).QueryContext(ctx, q, clinicaIdentificador)
	if err != nil {
		return nil, fmt.Errorf("listar pacientes: %w", err)
	}
	defer rows.Close()

	out := make([]Patient, 0)
	for rows.Next() {
		var p Patient
		if err := rows.Scan(&p.ID, &p.Identificacion, &p.Nombre, &p.FechaNacimiento, &p.Activo); err != nil {
			return nil, fmt.Errorf("leer paciente: %w", err)
		}
		out = append(out, p)
	}
	return out, rows.Err()
}

func (s *pgPatientStore) listContactos(ctx context.Context, tx *sql.Tx, clinicaIdent, pacienteID string, soloActivos bool) ([]PatientContact, error) {
	q := `
SELECT cp."id"::text, cp."pacienteId"::text, tc."codigo", tc."nombre",
       cp."valor", cp."esPrincipal", cp."activo"
FROM "ContactoPaciente" cp
JOIN "Clinica" c ON c."id" = cp."clinicaId"
JOIN "TipoContacto" tc ON tc."id" = cp."tipoContactoId"
WHERE c."identificador" = $1 AND cp."pacienteId" = $2`
	if soloActivos {
		q += ` AND cp."activo" = true`
	}
	q += ` ORDER BY tc."codigo", cp."esPrincipal" DESC, cp."valor"`

	var rows *sql.Rows
	var err error
	if tx != nil {
		rows, err = tx.QueryContext(ctx, q, clinicaIdent, pacienteID)
	} else {
		rows, err = postgres.Queryer(ctx, s.db).QueryContext(ctx, q, clinicaIdent, pacienteID)
	}
	if err != nil {
		return nil, fmt.Errorf("listar contactos: %w", err)
	}
	defer rows.Close()

	out := make([]PatientContact, 0)
	for rows.Next() {
		var ct PatientContact
		if err := rows.Scan(&ct.ID, &ct.PacienteID, &ct.TipoCodigo, &ct.TipoNombre, &ct.Valor, &ct.EsPrincipal, &ct.Activo); err != nil {
			return nil, fmt.Errorf("leer contacto: %w", err)
		}
		out = append(out, ct)
	}
	return out, rows.Err()
}

func (s *pgPatientStore) GetPaciente(ctx context.Context, clinicaIdent, id string) (Patient, error) {
	var p Patient
	err := postgres.Queryer(ctx, s.db).QueryRowContext(ctx, `
SELECT p."id"::text, p."identificacion", p."nombre",
       p."fechaNacimiento"::text, p."activo"
FROM "Paciente" p
JOIN "Clinica" c ON c."id" = p."clinicaId"
WHERE c."identificador" = $1 AND p."id" = $2`,
		clinicaIdent, id,
	).Scan(&p.ID, &p.Identificacion, &p.Nombre, &p.FechaNacimiento, &p.Activo)
	if errors.Is(err, sql.ErrNoRows) {
		return Patient{}, errPacienteFueraDeClinica
	}
	if err != nil {
		return Patient{}, fmt.Errorf("consultar paciente: %w", err)
	}
	cts, err := s.listContactos(ctx, nil, clinicaIdent, id, true)
	if err != nil {
		return Patient{}, err
	}
	p.Contactos = cts
	return p, nil
}

func (s *pgPatientStore) insertContactoTx(ctx context.Context, tx *sql.Tx, clinicaIdent, pacienteID string, in ContactInput) (PatientContact, error) {
	var tipoID string
	err := tx.QueryRowContext(ctx,
		`SELECT "id"::text FROM "TipoContacto" WHERE "codigo" = $1`, in.TipoCodigo,
	).Scan(&tipoID)
	if errors.Is(err, sql.ErrNoRows) {
		return PatientContact{}, errContactoTipoInvalido
	}
	if err != nil {
		return PatientContact{}, fmt.Errorf("consultar tipo contacto: %w", err)
	}

	if in.EsPrincipal {
		_, err = tx.ExecContext(ctx, `
UPDATE "ContactoPaciente" cp SET "esPrincipal" = false, "actualizadoEn" = now()
FROM "Clinica" c
WHERE c."id" = cp."clinicaId" AND c."identificador" = $1
  AND cp."pacienteId" = $2 AND cp."tipoContactoId" = $3
  AND cp."esPrincipal" = true AND cp."activo" = true`,
			clinicaIdent, pacienteID, tipoID,
		)
		if err != nil {
			return PatientContact{}, fmt.Errorf("limpiar principal: %w", err)
		}
	}

	var ct PatientContact
	err = tx.QueryRowContext(ctx, `
INSERT INTO "ContactoPaciente" (
  "clinicaId", "pacienteId", "tipoContactoId", "valor", "esPrincipal"
) VALUES (
  (SELECT "id" FROM "Clinica" WHERE "identificador" = $1),
  $2, $3, $4, $5
)
RETURNING "id"::text, "pacienteId"::text, $6, (SELECT "nombre" FROM "TipoContacto" WHERE "id" = $3),
          "valor", "esPrincipal", "activo"`,
		clinicaIdent, pacienteID, tipoID, in.Valor, in.EsPrincipal, in.TipoCodigo,
	).Scan(&ct.ID, &ct.PacienteID, &ct.TipoCodigo, &ct.TipoNombre, &ct.Valor, &ct.EsPrincipal, &ct.Activo)
	if postgres.IsUniqueViolation(err, "ContactoPacientePrincipalUq") {
		return PatientContact{}, errContactoPrincipalDup
	}
	if postgres.IsCheckViolation(err) || postgres.IsNotNullViolation(err) {
		return PatientContact{}, errContactoDatosInvalidos
	}
	if postgres.IsForeignKeyViolation(err) {
		return PatientContact{}, errPacienteFueraDeClinica
	}
	if err != nil {
		return PatientContact{}, fmt.Errorf("crear contacto: %w", err)
	}
	return ct, nil
}

func (s *pgPatientStore) CreatePaciente(ctx context.Context, clinicaIdent, identificacion, nombre, fechaNac string, contactos []ContactInput, actor audit.Actor) (Patient, error) {
	tx, err := postgres.Begin(ctx, s.db)
	if err != nil {
		return Patient{}, fmt.Errorf("abrir transacción: %w", err)
	}
	defer tx.Rollback()

	var p Patient
	err = tx.QueryRowContext(ctx, `
INSERT INTO "Paciente" ("clinicaId", "identificacion", "nombre", "fechaNacimiento")
VALUES ((SELECT "id" FROM "Clinica" WHERE "identificador" = $1), $2, $3, $4::date)
RETURNING "id"::text, "identificacion", "nombre", "fechaNacimiento"::text, "activo"`,
		clinicaIdent, identificacion, nombre, fechaNac,
	).Scan(&p.ID, &p.Identificacion, &p.Nombre, &p.FechaNacimiento, &p.Activo)
	if postgres.IsUniqueViolation(err, "PacienteIdentificacionUq") {
		return Patient{}, errPacienteDuplicado
	}
	if postgres.IsCheckViolation(err) || postgres.IsNotNullViolation(err) {
		return Patient{}, errPacienteDatosInvalidos
	}
	if err != nil {
		return Patient{}, fmt.Errorf("crear paciente: %w", err)
	}

	p.Contactos = make([]PatientContact, 0, len(contactos))
	for _, in := range contactos {
		ct, err := s.insertContactoTx(ctx, tx, clinicaIdent, p.ID, in)
		if err != nil {
			return Patient{}, err
		}
		// RF18: escritura de datos de contacto con su rastro en la misma transacción.
		if err := audit.Insert(ctx, tx, clinicaIdent, actor, audit.Evento{
			Accion: audit.AccionEscritura, Entidad: audit.EntidadContactoPaciente,
			EntidadID: ct.ID, PacienteID: p.ID,
			Metadata: map[string]any{"tipoCodigo": ct.TipoCodigo, "origen": "alta_paciente"},
		}); err != nil {
			return Patient{}, err
		}
		p.Contactos = append(p.Contactos, ct)
	}
	if err := tx.Commit(); err != nil {
		return Patient{}, fmt.Errorf("commit paciente: %w", err)
	}
	return p, nil
}

func (s *pgPatientStore) UpdatePaciente(ctx context.Context, clinicaIdent, id string, patch PatientPatch, actor audit.Actor) (Patient, error) {
	cur, err := s.GetPaciente(ctx, clinicaIdent, id)
	if err != nil {
		return Patient{}, err
	}
	if patch.Identificacion != nil {
		cur.Identificacion = *patch.Identificacion
	}
	if patch.Nombre != nil {
		cur.Nombre = *patch.Nombre
	}
	if patch.FechaNacimiento != nil {
		cur.FechaNacimiento = *patch.FechaNacimiento
	}
	if patch.Activo != nil {
		cur.Activo = *patch.Activo
	}

	// m-07: el UPDATE y el rastro de lectura RF18 (la respuesta expone los
	// contactos) se confirman en la misma transacción; antes el cambio ya
	// estaba aplicado cuando la bitácora podía fallar con un 500.
	tx, err := postgres.Begin(ctx, s.db)
	if err != nil {
		return Patient{}, fmt.Errorf("abrir transacción: %w", err)
	}
	defer tx.Rollback()

	var p Patient
	err = tx.QueryRowContext(ctx, `
UPDATE "Paciente" p SET
  "identificacion" = $3,
  "nombre" = $4,
  "fechaNacimiento" = $5::date,
  "activo" = $6,
  "actualizadoEn" = now()
FROM "Clinica" c
WHERE c."id" = p."clinicaId" AND c."identificador" = $1 AND p."id" = $2
RETURNING p."id"::text, p."identificacion", p."nombre", p."fechaNacimiento"::text, p."activo"`,
		clinicaIdent, id, cur.Identificacion, cur.Nombre, cur.FechaNacimiento, cur.Activo,
	).Scan(&p.ID, &p.Identificacion, &p.Nombre, &p.FechaNacimiento, &p.Activo)
	if errors.Is(err, sql.ErrNoRows) {
		return Patient{}, errPacienteFueraDeClinica
	}
	if postgres.IsUniqueViolation(err, "PacienteIdentificacionUq") {
		return Patient{}, errPacienteDuplicado
	}
	if postgres.IsCheckViolation(err) || postgres.IsNotNullViolation(err) {
		return Patient{}, errPacienteDatosInvalidos
	}
	if err != nil {
		return Patient{}, fmt.Errorf("actualizar paciente: %w", err)
	}
	cts, err := s.listContactos(ctx, tx, clinicaIdent, id, true)
	if err != nil {
		return Patient{}, err
	}
	p.Contactos = cts
	// RF18: lectura de contactos expuesta por la respuesta, con su rastro.
	if err := audit.Insert(ctx, tx, clinicaIdent, actor, audit.Evento{
		Accion: audit.AccionLectura, Entidad: audit.EntidadContactoPaciente,
		PacienteID: p.ID,
		Metadata:   map[string]any{"contactos": len(p.Contactos), "origen": "actualizacion_paciente"},
	}); err != nil {
		return Patient{}, fmt.Errorf("registrar lectura en la bitácora: %w", err)
	}
	if err := tx.Commit(); err != nil {
		return Patient{}, fmt.Errorf("commit paciente: %w", err)
	}
	return p, nil
}

func (s *pgPatientStore) CreateContacto(ctx context.Context, clinicaIdent, pacienteID string, in ContactInput, actor audit.Actor) (PatientContact, error) {
	if _, err := s.GetPaciente(ctx, clinicaIdent, pacienteID); err != nil {
		return PatientContact{}, err
	}
	tx, err := postgres.Begin(ctx, s.db)
	if err != nil {
		return PatientContact{}, fmt.Errorf("abrir transacción: %w", err)
	}
	defer tx.Rollback()
	ct, err := s.insertContactoTx(ctx, tx, clinicaIdent, pacienteID, in)
	if err != nil {
		return PatientContact{}, err
	}
	// RF18: escritura de datos de contacto con su rastro en la misma transacción.
	if err := audit.Insert(ctx, tx, clinicaIdent, actor, audit.Evento{
		Accion: audit.AccionEscritura, Entidad: audit.EntidadContactoPaciente,
		EntidadID: ct.ID, PacienteID: ct.PacienteID,
		Metadata: map[string]any{"tipoCodigo": ct.TipoCodigo},
	}); err != nil {
		return PatientContact{}, err
	}
	if err := tx.Commit(); err != nil {
		return PatientContact{}, fmt.Errorf("commit contacto: %w", err)
	}
	return ct, nil
}

func (s *pgPatientStore) UpdateContacto(ctx context.Context, clinicaIdent, contactoID string, patch ContactPatch, actor audit.Actor) (PatientContact, error) {
	tx, err := postgres.Begin(ctx, s.db)
	if err != nil {
		return PatientContact{}, fmt.Errorf("abrir transacción: %w", err)
	}
	defer tx.Rollback()

	var cur PatientContact
	var tipoID string
	err = tx.QueryRowContext(ctx, `
SELECT cp."id"::text, cp."pacienteId"::text, tc."codigo", tc."nombre",
       cp."valor", cp."esPrincipal", cp."activo", cp."tipoContactoId"::text
FROM "ContactoPaciente" cp
JOIN "Clinica" c ON c."id" = cp."clinicaId"
JOIN "TipoContacto" tc ON tc."id" = cp."tipoContactoId"
WHERE c."identificador" = $1 AND cp."id" = $2`,
		clinicaIdent, contactoID,
	).Scan(&cur.ID, &cur.PacienteID, &cur.TipoCodigo, &cur.TipoNombre, &cur.Valor, &cur.EsPrincipal, &cur.Activo, &tipoID)
	if errors.Is(err, sql.ErrNoRows) {
		return PatientContact{}, errContactoFueraDeClinica
	}
	if err != nil {
		return PatientContact{}, fmt.Errorf("leer contacto: %w", err)
	}

	if patch.Valor != nil {
		cur.Valor = *patch.Valor
	}
	if patch.EsPrincipal != nil {
		cur.EsPrincipal = *patch.EsPrincipal
	}
	if patch.Activo != nil {
		cur.Activo = *patch.Activo
	}

	if cur.EsPrincipal && cur.Activo {
		_, err = tx.ExecContext(ctx, `
UPDATE "ContactoPaciente" cp SET "esPrincipal" = false, "actualizadoEn" = now()
FROM "Clinica" c
WHERE c."id" = cp."clinicaId" AND c."identificador" = $1
  AND cp."pacienteId" = $2 AND cp."tipoContactoId" = $3
  AND cp."id" <> $4
  AND cp."esPrincipal" = true AND cp."activo" = true`,
			clinicaIdent, cur.PacienteID, tipoID, contactoID,
		)
		if err != nil {
			return PatientContact{}, fmt.Errorf("limpiar principal: %w", err)
		}
	}

	var out PatientContact
	err = tx.QueryRowContext(ctx, `
UPDATE "ContactoPaciente" cp SET
  "valor" = $3, "esPrincipal" = $4, "activo" = $5, "actualizadoEn" = now()
FROM "Clinica" c
WHERE c."id" = cp."clinicaId" AND c."identificador" = $1 AND cp."id" = $2
RETURNING cp."id"::text, cp."pacienteId"::text,
          (SELECT "codigo" FROM "TipoContacto" WHERE "id" = cp."tipoContactoId"),
          (SELECT "nombre" FROM "TipoContacto" WHERE "id" = cp."tipoContactoId"),
          cp."valor", cp."esPrincipal", cp."activo"`,
		clinicaIdent, contactoID, cur.Valor, cur.EsPrincipal, cur.Activo,
	).Scan(&out.ID, &out.PacienteID, &out.TipoCodigo, &out.TipoNombre, &out.Valor, &out.EsPrincipal, &out.Activo)
	if errors.Is(err, sql.ErrNoRows) {
		return PatientContact{}, errContactoFueraDeClinica
	}
	if postgres.IsUniqueViolation(err, "ContactoPacientePrincipalUq") {
		return PatientContact{}, errContactoPrincipalDup
	}
	if postgres.IsCheckViolation(err) || postgres.IsNotNullViolation(err) {
		return PatientContact{}, errContactoDatosInvalidos
	}
	if err != nil {
		return PatientContact{}, fmt.Errorf("actualizar contacto: %w", err)
	}
	// RF18: escritura de datos de contacto con su rastro en la misma transacción.
	if err := audit.Insert(ctx, tx, clinicaIdent, actor, audit.Evento{
		Accion: audit.AccionEscritura, Entidad: audit.EntidadContactoPaciente,
		EntidadID: out.ID, PacienteID: out.PacienteID,
		Metadata: map[string]any{"tipoCodigo": out.TipoCodigo},
	}); err != nil {
		return PatientContact{}, err
	}
	if err := tx.Commit(); err != nil {
		return PatientContact{}, fmt.Errorf("commit contacto: %w", err)
	}
	return out, nil
}

func (s *pgPatientStore) ListCitasByPaciente(ctx context.Context, clinicaIdent, pacienteID string) ([]PatientAppointment, error) {
	// Asegura que el paciente existe en la clínica (404 vs lista vacía).
	var ok bool
	err := postgres.Queryer(ctx, s.db).QueryRowContext(ctx, `
SELECT true FROM "Paciente" p
JOIN "Clinica" c ON c."id" = p."clinicaId"
WHERE c."identificador" = $1 AND p."id" = $2`,
		clinicaIdent, pacienteID,
	).Scan(&ok)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, errPacienteFueraDeClinica
	}
	if err != nil {
		return nil, fmt.Errorf("verificar paciente: %w", err)
	}

	rows, err := postgres.Queryer(ctx, s.db).QueryContext(ctx, `
SELECT ci."id"::text, ci."inicio", ci."fin", ci."estado"::text,
       ci."profesionalId"::text, ci."servicioId"::text, ci."duracionMinutos"
FROM "Cita" ci
JOIN "Clinica" c ON c."id" = ci."clinicaId"
WHERE c."identificador" = $1 AND ci."pacienteId" = $2
ORDER BY ci."inicio" DESC`,
		clinicaIdent, pacienteID,
	)
	if err != nil {
		return nil, fmt.Errorf("listar citas: %w", err)
	}
	defer rows.Close()

	out := make([]PatientAppointment, 0)
	for rows.Next() {
		var a PatientAppointment
		var inicio, fin time.Time
		if err := rows.Scan(&a.ID, &inicio, &fin, &a.Estado, &a.ProfesionalID, &a.ServicioID, &a.DuracionMinutos); err != nil {
			return nil, fmt.Errorf("leer cita: %w", err)
		}
		a.Inicio = inicio.UTC().Format(time.RFC3339)
		a.Fin = fin.UTC().Format(time.RFC3339)
		out = append(out, a)
	}
	return out, rows.Err()
}

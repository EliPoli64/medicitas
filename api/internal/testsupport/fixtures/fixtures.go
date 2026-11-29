// Package fixtures crea datos de prueba directamente en PostgreSQL para las
// pruebas de integración: clínica, usuario, profesional, servicio, horario y
// cita.
//
// Vive en un paquete aparte para que las pruebas de varios módulos
// (incluidos los que no pueden importarse entre sí) compartan los mismos
// fixtures sin ciclos de importación.
package fixtures

import (
	"context"
	"crypto/rand"
	"database/sql"
	"encoding/json"
	"fmt"
	"testing"
	"time"
)

// Execer es el subconjunto de *sql.DB que necesitan los fixtures.
type Execer interface {
	ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
}

// Sufijo devuelve 12 caracteres hex aleatorios, únicos entre procesos de prueba en paralelo (a diferencia del reloj).
func Sufijo() string {
	var b [6]byte
	_, _ = rand.Read(b[:])
	return fmt.Sprintf("%x", b)
}

// NewUUID devuelve un uuid v4 aleatorio.
func NewUUID() string {
	var b [16]byte
	_, _ = rand.Read(b[:])
	b[6] = (b[6] & 0x0f) | 0x40
	b[8] = (b[8] & 0x3f) | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[0:4], b[4:6], b[6:8], b[8:10], b[10:16])
}

// MustExec ejecuta una sentencia y falla la prueba si no se puede ejecutar.
func MustExec(ctx context.Context, t testing.TB, db Execer, query string, args ...any) {
	t.Helper()
	if _, err := db.ExecContext(ctx, query, args...); err != nil {
		t.Fatalf("%s: %v", query, err)
	}
}

// ProximoLunesLocal devuelve el próximo lunes (no hoy) a las 00:00 local de
// Costa Rica, junto con su ISO day-of-week (1 = lunes).
func ProximoLunesLocal() (time.Time, int) {
	loc, _ := time.LoadLocation("America/Costa_Rica")
	now := time.Now().In(loc)
	wd := int(now.Weekday()) // domingo=0
	days := (1 - wd + 7) % 7
	if days == 0 {
		days = 7
	}
	return now.AddDate(0, 0, days), 1
}

// AgendaVersion crea una clínica con usuario, profesional, especialidad,
// servicio y asociación profesional-servicio. Devuelve los ids.
func AgendaVersion(t testing.TB, db *sql.DB) (clinicaID, profesionalID, servicioID, usuarioID string) {
	t.Helper()
	suf := Sufijo()
	ident := fmt.Sprintf("clinica-%s", suf)

	clinicaID = NewUUID()
	usuarioID = NewUUID()
	especialidadID := NewUUID()
	profesionalID = NewUUID()
	servicioID = NewUUID()

	ctx := context.Background()

	// Asegura el rol de profesional; varias pruebas comparten el mismo rol.
	MustExec(ctx, t, db,
		`INSERT INTO "Rol" ("id", "codigo", "nombre") VALUES (gen_random_uuid(), 'profesional', 'Profesional') ON CONFLICT ("codigo") DO NOTHING`)
	var rolID string
	if err := db.QueryRow(`SELECT "id"::text FROM "Rol" WHERE "codigo" = 'profesional'`).Scan(&rolID); err != nil {
		t.Fatalf("obtener rol profesional: %v", err)
	}

	MustExec(ctx, t, db,
		`INSERT INTO "Clinica" ("id", "identificador", "nombre") VALUES ($1::uuid, $2, $3)`,
		clinicaID, ident, "Clínica "+ident)
	MustExec(ctx, t, db,
		`INSERT INTO "Usuario" ("id", "idpSub", "clinicaId", "rolId", "activo") VALUES ($1::uuid, $2, $3::uuid, $4::uuid, true)`,
		usuarioID, fmt.Sprintf("idp-%s", suf), clinicaID, rolID)
	MustExec(ctx, t, db,
		`INSERT INTO "Especialidad" ("id", "codigo", "nombre") VALUES ($1::uuid, $2, $3)`,
		especialidadID, fmt.Sprintf("esp-%s", suf), fmt.Sprintf("Especialidad %s", suf))
	MustExec(ctx, t, db,
		`INSERT INTO "Profesional" ("id", "clinicaId", "usuarioId", "especialidadId", "activo") VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, true)`,
		profesionalID, clinicaID, usuarioID, especialidadID)
	MustExec(ctx, t, db,
		`INSERT INTO "Servicio" ("id", "clinicaId", "nombre", "duracionMinutos", "especialidadId", "activo") VALUES ($1::uuid, $2::uuid, $3, 30, $4::uuid, true)`,
		servicioID, clinicaID, fmt.Sprintf("Servicio %s", suf), especialidadID)
	MustExec(ctx, t, db,
		`INSERT INTO "ProfesionalServicio" ("clinicaId", "profesionalId", "servicioId") VALUES ($1::uuid, $2::uuid, $3::uuid)`,
		clinicaID, profesionalID, servicioID)

	return clinicaID, profesionalID, servicioID, usuarioID
}

// HorarioYPaciente crea un horario de atención de 09:00 a 13:00 en el
// próximo lunes y un paciente, para poder insertar citas válidas. Devuelve
// la hora base de una cita y el id del paciente.
func HorarioYPaciente(t testing.TB, db *sql.DB, clinicaID, profesionalID string) (citaBase time.Time, pacienteID string) {
	t.Helper()
	ctx := context.Background()
	pacienteID = NewUUID()
	suf := Sufijo()
	MustExec(ctx, t, db,
		`INSERT INTO "Paciente" ("id", "clinicaId", "identificacion", "nombre", "fechaNacimiento") VALUES ($1::uuid, $2::uuid, $3, $4, '2000-01-01')`,
		pacienteID, clinicaID, fmt.Sprintf("id-%s", suf), fmt.Sprintf("Paciente %s", suf))

	lunes, dow := ProximoLunesLocal()
	MustExec(ctx, t, db,
		`INSERT INTO "HorarioAtencion" ("clinicaId", "profesionalId", "diaSemana", "horaInicio", "horaFin", "vigenteDesde", "vigenteHasta", "activo")
		 VALUES ($1::uuid, $2::uuid, $3, '09:00:00', '13:00:00', current_date - interval '1 year', current_date + interval '1 year', true)`,
		clinicaID, profesionalID, dow)

	loc, _ := time.LoadLocation("America/Costa_Rica")
	inicioLocal := time.Date(lunes.Year(), lunes.Month(), lunes.Day(), 10, 0, 0, 0, loc)
	return inicioLocal, pacienteID
}

// CitaReservada inserta una cita válida en el horario creado por
// HorarioYPaciente. El offset permite desplazar el inicio dentro de la franja
// para evitar solapes.
func CitaReservada(t testing.TB, db *sql.DB, clinicaID, profesionalID, servicioID, pacienteID string, citaBase time.Time, offsetMin int) string {
	t.Helper()
	inicio := citaBase.Add(time.Duration(offsetMin) * time.Minute)
	citaID := NewUUID()
	MustExec(context.Background(), t, db,
		`INSERT INTO "Cita" ("id", "clinicaId", "pacienteId", "profesionalId", "servicioId", "inicio", "duracionMinutos", "fin", "estado")
		 VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::uuid, $6::timestamptz, 30, $6::timestamptz + interval '30 minutes', 'reservada')`,
		citaID, clinicaID, pacienteID, profesionalID, servicioID, inicio.UTC())
	return citaID
}

// SegundoProfesional crea un profesional adicional en la misma clínica,
// habilitado para el mismo servicio y con horario en la misma franja.
func SegundoProfesional(t testing.TB, db *sql.DB, clinicaID, servicioID string, _ time.Time) (profesionalID, usuarioID string) {
	t.Helper()
	ctx := context.Background()
	suf := Sufijo()
	usuarioID = NewUUID()
	profesionalID = NewUUID()

	var rolID, especialidadID string
	if err := db.QueryRow(`SELECT "id"::text FROM "Rol" WHERE "codigo" = 'profesional'`).Scan(&rolID); err != nil {
		t.Fatalf("obtener rol profesional: %v", err)
	}
	if err := db.QueryRow(`SELECT "especialidadId"::text FROM "Servicio" WHERE "id" = $1::uuid`, servicioID).Scan(&especialidadID); err != nil {
		t.Fatalf("obtener especialidad del servicio: %v", err)
	}

	MustExec(ctx, t, db,
		`INSERT INTO "Usuario" ("id", "idpSub", "clinicaId", "rolId", "activo") VALUES ($1::uuid, $2, $3::uuid, $4::uuid, true)`,
		usuarioID, fmt.Sprintf("idp2-%s", suf), clinicaID, rolID)
	MustExec(ctx, t, db,
		`INSERT INTO "Profesional" ("id", "clinicaId", "usuarioId", "especialidadId", "activo") VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, true)`,
		profesionalID, clinicaID, usuarioID, especialidadID)
	MustExec(ctx, t, db,
		`INSERT INTO "ProfesionalServicio" ("clinicaId", "profesionalId", "servicioId") VALUES ($1::uuid, $2::uuid, $3::uuid)`,
		clinicaID, profesionalID, servicioID)

	_, dow := ProximoLunesLocal()
	MustExec(ctx, t, db,
		`INSERT INTO "HorarioAtencion" ("clinicaId", "profesionalId", "diaSemana", "horaInicio", "horaFin", "vigenteDesde", "vigenteHasta", "activo")
		 VALUES ($1::uuid, $2::uuid, $3, '09:00:00', '13:00:00', current_date - interval '1 year', current_date + interval '1 year', true)`,
		clinicaID, profesionalID, dow)
	return profesionalID, usuarioID
}

// VersionDeAgenda lee la versión autoritativa de una agenda.
func VersionDeAgenda(t testing.TB, db *sql.DB, clinicaID, profesionalID string) int64 {
	t.Helper()
	var v int64
	err := db.QueryRow(
		`SELECT "version" FROM "AgendaVersion" WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid`,
		clinicaID, profesionalID,
	).Scan(&v)
	if err != nil {
		t.Fatalf("leer AgendaVersion: %v", err)
	}
	return v
}

// ISOWeekday devuelve el día de la semana ISO (1 = lunes … 7 = domingo).
func ISOWeekday(w time.Weekday) int {
	wd := int(w)
	if wd == 0 {
		return 7
	}
	return wd
}

// EspaciosHoraLocal extrae las horas locales ("HH:MM:SS") de la respuesta de
// disponibilidad.
func EspaciosHoraLocal(t testing.TB, raw string) []string {
	t.Helper()
	var out struct {
		Espacios []struct {
			HoraLocal string `json:"horaLocal"`
		} `json:"espacios"`
	}
	if err := json.Unmarshal([]byte(raw), &out); err != nil {
		t.Fatalf("decodificar disponibilidad: %v", err)
	}
	horas := make([]string, 0, len(out.Espacios))
	for _, e := range out.Espacios {
		horas = append(horas, e.HoraLocal)
	}
	return horas
}

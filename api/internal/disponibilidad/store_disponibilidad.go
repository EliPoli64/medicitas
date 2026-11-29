package disponibilidad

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

	"medicitas/api/internal/platform/availabilitycache"
	"medicitas/api/internal/platform/postgres"
)

// NewPGDisponibilidadStore construye el store sobre PostgreSQL.
func NewPGDisponibilidadStore(database *sql.DB) DisponibilidadStore {
	return newPGDisponibilidadStore(database)
}

// SetDisponibilidadStore inyecta el store del módulo (arranque o tests).
func SetDisponibilidadStore(s DisponibilidadStore) { disponibilidadStore = s }

// CurrentDisponibilidadStore devuelve el store activo (nil si no hay).
func CurrentDisponibilidadStore() DisponibilidadStore { return disponibilidadStore }

// Loader calcula la disponibilidad real cuando la caché no tiene el snapshot
// (MISS). Es el puente entre el cálculo de RF7 y la caché.
type Loader interface {
	Load(context.Context, availabilitycache.Request) (availabilitycache.Snapshot, error)
}

// NewLoader construye el loader sobre el store de disponibilidad.
func NewLoader(store DisponibilidadStore) Loader {
	return newDisponibilidadLoader(store)
}

// SetLoader inyecta el loader de disponibilidad (arranque o tests).
func SetLoader(l Loader) { loaderDisponibilidad = l }

// disponibilidadStore es el store global (inyectable en tests).
var disponibilidadStore DisponibilidadStore

// --- Store Postgres (consultas servidas por los índices del esquema) ---

type pgDisponibilidadStore struct {
	db *sql.DB
}

func newPGDisponibilidadStore(database *sql.DB) *pgDisponibilidadStore {
	return &pgDisponibilidadStore{db: database}
}

func (s *pgDisponibilidadStore) ZonaHoraria(ctx context.Context, clinicaIdent string) (string, error) {
	var zona string
	err := postgres.Queryer(ctx, s.db).QueryRowContext(ctx,
		`SELECT c."zonaHoraria" FROM "Clinica" c WHERE c."identificador" = $1`,
		clinicaIdent,
	).Scan(&zona)
	if err != nil {
		return "", fmt.Errorf("consultar zona horaria: %w", err)
	}
	return zona, nil
}

func (s *pgDisponibilidadStore) ServicioDispo(ctx context.Context, clinicaIdent, servicioID string) (int, bool, error) {
	var duracion int
	var activo bool
	err := postgres.Queryer(ctx, s.db).QueryRowContext(ctx, `
SELECT s."duracionMinutos", s."activo"
FROM "Servicio" s
JOIN "Clinica" c ON c."id" = s."clinicaId"
WHERE c."identificador" = $1 AND s."id" = $2`,
		clinicaIdent, servicioID,
	).Scan(&duracion, &activo)
	if errors.Is(err, sql.ErrNoRows) {
		return 0, false, errServicioDispoFuera
	}
	if err != nil {
		return 0, false, fmt.Errorf("consultar servicio: %w", err)
	}
	return duracion, activo, nil
}

func (s *pgDisponibilidadStore) ProfesionalDispo(ctx context.Context, clinicaIdent, profesionalID string) (ProfesionalDispo, error) {
	var p ProfesionalDispo
	err := postgres.Queryer(ctx, s.db).QueryRowContext(ctx, `
SELECT p."id"::text, u."idpSub", e."nombre", p."activo"
FROM "Profesional" p
JOIN "Clinica" c      ON c."id" = p."clinicaId"
JOIN "Usuario" u      ON u."id" = p."usuarioId" AND u."clinicaId" = p."clinicaId"
JOIN "Especialidad" e ON e."id" = p."especialidadId"
WHERE c."identificador" = $1 AND p."id" = $2`,
		clinicaIdent, profesionalID,
	).Scan(&p.ID, &p.IdpSub, &p.Especialidad, &p.Activo)
	if errors.Is(err, sql.ErrNoRows) {
		return ProfesionalDispo{}, errProfesionalDispoFuera
	}
	if err != nil {
		return ProfesionalDispo{}, fmt.Errorf("consultar profesional: %w", err)
	}
	return p, nil
}

func (s *pgDisponibilidadStore) ProfesionalHabilitado(ctx context.Context, clinicaIdent, profesionalID, servicioID string) (bool, error) {
	var ok bool
	err := postgres.Queryer(ctx, s.db).QueryRowContext(ctx, `
SELECT EXISTS (
    SELECT 1
    FROM "ProfesionalServicio" ps
    JOIN "Clinica" c ON c."id" = ps."clinicaId"
    WHERE c."identificador" = $1
      AND ps."profesionalId" = $2
      AND ps."servicioId" = $3
)`,
		clinicaIdent, profesionalID, servicioID,
	).Scan(&ok)
	if err != nil {
		return false, fmt.Errorf("consultar habilitación: %w", err)
	}
	return ok, nil
}

func (s *pgDisponibilidadStore) ProfesionalesDelServicio(ctx context.Context, clinicaIdent, servicioID string) ([]ProfesionalDispo, error) {
	rows, err := postgres.Queryer(ctx, s.db).QueryContext(ctx, `
SELECT p."id"::text, u."idpSub", e."nombre", p."activo"
FROM "ProfesionalServicio" ps
JOIN "Clinica" c      ON c."id" = ps."clinicaId"
JOIN "Profesional" p  ON p."id" = ps."profesionalId" AND p."clinicaId" = ps."clinicaId"
JOIN "Usuario" u      ON u."id" = p."usuarioId" AND u."clinicaId" = p."clinicaId"
JOIN "Especialidad" e ON e."id" = p."especialidadId"
WHERE c."identificador" = $1 AND ps."servicioId" = $2 AND p."activo" = true
ORDER BY e."nombre", u."idpSub"`,
		clinicaIdent, servicioID)
	if err != nil {
		return nil, fmt.Errorf("listar profesionales del servicio: %w", err)
	}
	defer rows.Close()

	out := make([]ProfesionalDispo, 0)
	for rows.Next() {
		var p ProfesionalDispo
		if err := rows.Scan(&p.ID, &p.IdpSub, &p.Especialidad, &p.Activo); err != nil {
			return nil, fmt.Errorf("leer profesional: %w", err)
		}
		out = append(out, p)
	}
	return out, rows.Err()
}

func (s *pgDisponibilidadStore) DatosAgenda(ctx context.Context, clinicaIdent, profesionalID string, desde, hasta time.Time) (DatosAgenda, error) {
	desdeStr, hastaStr := desde.Format("2006-01-02"), hasta.Format("2006-01-02")
	var out DatosAgenda

	// Horarios activos cuya vigencia toca el rango.
	// Índice: HorarioAtencionProfesionalIdx (clinicaId, profesionalId, diaSemana) WHERE activo.
	rows, err := postgres.Queryer(ctx, s.db).QueryContext(ctx, `
SELECT h."diaSemana", h."horaInicio", h."horaFin", h."vigenteDesde"::text, h."vigenteHasta"::text
FROM "HorarioAtencion" h
JOIN "Clinica" c ON c."id" = h."clinicaId"
WHERE c."identificador" = $1
  AND h."profesionalId" = $2
  AND h."activo" = true
  AND h."vigenteDesde" <= $4::date
  AND (h."vigenteHasta" IS NULL OR h."vigenteHasta" >= $3::date)`,
		clinicaIdent, profesionalID, desdeStr, hastaStr)
	if err != nil {
		return DatosAgenda{}, fmt.Errorf("consultar horarios: %w", err)
	}
	for rows.Next() {
		var h HorarioAgenda
		// pgx entrega las columnas time como texto ("08:00:00").
		var inicio, fin string
		var hasta sql.NullString
		if err := rows.Scan(&h.DiaSemana, &inicio, &fin, &h.VigenteDesde, &hasta); err != nil {
			rows.Close()
			return DatosAgenda{}, fmt.Errorf("leer horario: %w", err)
		}
		if hasta.Valid {
			h.VigenteHasta = hasta.String
		}
		// Segundos > 0 en el horario: el inicio se redondea hacia arriba y el
		// fin hacia abajo, para que todo espacio calculado cumpla el trigger.
		min, seg, ok := minutosHoraTexto(inicio)
		if !ok {
			rows.Close()
			return DatosAgenda{}, fmt.Errorf("horaInicio inválida: %q", inicio)
		}
		h.MinutoInicio = min
		if seg > 0 {
			h.MinutoInicio++
		}
		if min, _, ok = minutosHoraTexto(fin); !ok {
			rows.Close()
			return DatosAgenda{}, fmt.Errorf("horaFin inválida: %q", fin)
		}
		h.MinutoFin = min
		out.Horarios = append(out.Horarios, h)
	}
	if err := rows.Err(); err != nil {
		return DatosAgenda{}, fmt.Errorf("iterar horarios: %w", err)
	}

	// Bloqueos que tocan el rango.
	// Índice: BloqueoProfesionalRangoIdx (clinicaId, profesionalId, inicio, fin).
	bRows, err := postgres.Queryer(ctx, s.db).QueryContext(ctx, `
SELECT b."inicio", b."fin"
FROM "Bloqueo" b
JOIN "Clinica" c ON c."id" = b."clinicaId"
WHERE c."identificador" = $1
  AND b."profesionalId" = $2
  AND b."inicio" < $4::timestamptz
  AND b."fin"    > $3::timestamptz`,
		clinicaIdent, profesionalID, desde.Format(time.RFC3339), hasta.Format(time.RFC3339))
	if err != nil {
		return DatosAgenda{}, fmt.Errorf("consultar bloqueos: %w", err)
	}
	for bRows.Next() {
		var r Rango
		if err := bRows.Scan(&r.Inicio, &r.Fin); err != nil {
			bRows.Close()
			return DatosAgenda{}, fmt.Errorf("leer bloqueo: %w", err)
		}
		out.Bloqueos = append(out.Bloqueos, r)
	}
	if err := bRows.Err(); err != nil {
		return DatosAgenda{}, fmt.Errorf("iterar bloqueos: %w", err)
	}

	// Citas vigentes que tocan el rango. Solo 'reservada' ocupa espacio: al
	// cancelar o reprogramar se libera de inmediato (I7), y atendida/ausente
	// son desenlaces de citas ya pasadas.
	//
	// El trigger validarCitaEnHorario prohíbe citas que crucen la medianoche
	// local; por eso toda cita que toca [desde, hasta) empieza dentro del
	// rango y basta acotar "inicio". Así la consulta se sirve por completo de
	// CitaProfesionalInicioIdx (rango cerrado sobre la tercera columna).
	// Índice: CitaProfesionalInicioIdx (clinicaId, profesionalId, inicio) WHERE estado='reservada'.
	cRows, err := postgres.Queryer(ctx, s.db).QueryContext(ctx, `
SELECT ci."inicio", ci."fin"
FROM "Cita" ci
JOIN "Clinica" c ON c."id" = ci."clinicaId"
WHERE c."identificador" = $1
  AND ci."profesionalId" = $2
  AND ci."estado" = 'reservada'
  AND ci."inicio" >= $3::timestamptz
  AND ci."inicio" <  $4::timestamptz`,
		clinicaIdent, profesionalID, desde.Format(time.RFC3339), hasta.Format(time.RFC3339))
	if err != nil {
		return DatosAgenda{}, fmt.Errorf("consultar citas: %w", err)
	}
	for cRows.Next() {
		var r Rango
		if err := cRows.Scan(&r.Inicio, &r.Fin); err != nil {
			cRows.Close()
			return DatosAgenda{}, fmt.Errorf("leer cita: %w", err)
		}
		out.Citas = append(out.Citas, r)
	}
	if err := cRows.Err(); err != nil {
		return DatosAgenda{}, fmt.Errorf("iterar citas: %w", err)
	}
	return out, nil
}

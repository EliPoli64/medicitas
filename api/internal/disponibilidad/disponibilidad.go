package disponibilidad

// RF7: calcular los espacios disponibles de un profesional en una fecha a
// partir de su horario, la duración del servicio solicitado, sus bloqueos y
// sus citas vigentes.
// RF8: consultar la disponibilidad por servicio en un rango de fechas,
// devolviendo los profesionales que tienen espacio y cuáles son.
//
// El cálculo es un espejo deliberado del trigger validarCitaEnHorario del
// motor (I3): el espacio debe caber ENTRE un solo bloque de horario vigente
// para ese día de la semana y no solapar bloqueos ni citas vigentes (estado
// reservada). Así, todo espacio que aquí se ofrece es reservable según la BD.
//
// La duración viene siempre del servicio (I4): la API nunca la recibe del
// cliente. Los inicios se alinean a una rejilla de `pasoMinutos` desde la
// medianoche local de la clínica y los espacios que ya comenzaron no se
// ofrecen (disponibilidad hacia adelante, RF6).
//
// Al integrar la caché (RF7 servido desde Redis, docs/etapa1/cache-disponibilidad.md)
// este cálculo será el LoaderFunc; la forma del dato (espacios inicio/fin por
// clínica+profesional+servicio+fecha) ya coincide con availabilitycache.
//
// Tenant (I5): la clínica sale de "Usuario"."idpSub" vía identidad.ClinicaFromContext; `?clinicaId=` se ignora.
// Índices que sirven estas consultas: docs/etapa1/disponibilidad.md.

import (
	"context"
	"errors"
	"fmt"
	"sort"
	"strconv"
	"strings"
	"time"
)

var (
	errServicioDispoFuera       = errors.New("servicio no encontrado en la clínica")
	errServicioDispoInactivo    = errors.New("el servicio no está activo")
	errProfesionalDispoFuera    = errors.New("profesional no encontrado en la clínica")
	errProfesionalDispoInactivo = errors.New("el profesional no está activo")
	errProfesionalSinServicio   = errors.New("el profesional no está habilitado para el servicio")
	errFechaDispoInvalida       = errors.New("fecha inválida; usar YYYY-MM-DD")
	errRangoDispoInvalido       = errors.New("rango de fechas inválido: desde debe ser <= hasta y no exceder 62 días")
	errPasoDispoInvalido        = errors.New("pasoMinutos debe estar entre 5 y 120")
)

const (
	pasoDispoDefault  = 30
	pasoDispoMin      = 5
	pasoDispoMax      = 120
	rangoDispoMaxDias = 62
	minutosPorDia     = 24 * 60
)

// Espacio es un intervalo disponible calculado (RF7). Inicio/Fin viajan como
// instantes RFC3339 en la zona de la clínica; horaLocal es la lectura cómoda
// del reloj local ("HH:MM").
type Espacio struct {
	Inicio    time.Time `json:"inicio"`
	Fin       time.Time `json:"fin"`
	HoraLocal string    `json:"horaLocal"`
}

// Rango es un intervalo absoluto (bloqueo o cita vigente) que toca el rango
// consultado.
type Rango struct {
	Inicio time.Time `json:"inicio"`
	Fin    time.Time `json:"fin"`
}

// HorarioAgenda es un bloque de "HorarioAtencion" traducido a minutos locales
// del día, con su vigencia como fechas "YYYY-MM-DD".
type HorarioAgenda struct {
	DiaSemana    int    `json:"diaSemana"` // 1=lunes … 7=domingo
	MinutoInicio int    `json:"minutoInicio"`
	MinutoFin    int    `json:"minutoFin"`
	VigenteDesde string `json:"vigenteDesde"`
	VigenteHasta string `json:"vigenteHasta"` // "" = sin límite
}

// DatosAgenda es la materia prima del cálculo: horarios, bloqueos y citas
// vigentes que tocan el rango consultado de un profesional.
type DatosAgenda struct {
	Horarios []HorarioAgenda
	Bloqueos []Rango
	Citas    []Rango
}

// ProfesionalDispo identifica a un profesional para la consulta de
// disponibilidad (RF7/RF8).
type ProfesionalDispo struct {
	ID           string `json:"id"`
	IdpSub       string `json:"idpSub"`
	Especialidad string `json:"especialidad"`
	Activo       bool   `json:"activo"`
}

// DisponibilidadStore abstrae la persistencia de RF7/RF8 (tests sin Postgres).
type DisponibilidadStore interface {
	ZonaHoraria(ctx context.Context, clinicaIdent string) (string, error)
	// ServicioDispo resuelve la duración del servicio (I4). errServicioDispoFuera si no es de la clínica.
	ServicioDispo(ctx context.Context, clinicaIdent, servicioID string) (duracionMinutos int, activo bool, err error)
	// ProfesionalDispo resuelve el profesional dentro de la clínica (I5).
	ProfesionalDispo(ctx context.Context, clinicaIdent, profesionalID string) (ProfesionalDispo, error)
	// ProfesionalHabilitado indica si el profesional atiende ese servicio (RF4).
	ProfesionalHabilitado(ctx context.Context, clinicaIdent, profesionalID, servicioID string) (bool, error)
	// ProfesionalesDelServicio lista los profesionales activos habilitados (RF8).
	ProfesionalesDelServicio(ctx context.Context, clinicaIdent, servicioID string) ([]ProfesionalDispo, error)
	// DatosAgenda carga horarios, bloqueos y citas vigentes que tocan [desde, hasta).
	DatosAgenda(ctx context.Context, clinicaIdent, profesionalID string, desde, hasta time.Time) (DatosAgenda, error)
}

// --- Cálculo puro (sin BD): unit-testeable tal cual ---

type rangoMin struct{ a, b int } // [a, b) en minutos locales del día

// espaciosDelDia calcula los espacios de una fecha local de la clínica.
func espaciosDelDia(datos DatosAgenda, fecha time.Time, zona *time.Location, duracionMin, pasoMin int, ahora time.Time) []Espacio {
	dia := time.Date(fecha.Year(), fecha.Month(), fecha.Day(), 0, 0, 0, 0, zona)
	diaFin := dia.AddDate(0, 0, 1)
	isoDow := int(dia.Weekday()) // domingo=0 → 7
	if isoDow == 0 {
		isoDow = 7
	}
	fechaStr := dia.Format("2006-01-02")

	// Ocupados del día en minutos locales, recortados al día. Esto absorbe
	// bloqueos multidía (una vacación larga cruza muchas fechas).
	ocup := make([]rangoMin, 0, len(datos.Bloqueos)+len(datos.Citas))
	for _, grupo := range [][]Rango{datos.Bloqueos, datos.Citas} {
		for _, r := range grupo {
			if !r.Inicio.Before(diaFin) || !r.Fin.After(dia) {
				continue
			}
			a := int(r.Inicio.Sub(dia) / time.Minute)
			b := int(r.Fin.Sub(dia) / time.Minute)
			if a < 0 {
				a = 0
			}
			if b > minutosPorDia {
				b = minutosPorDia
			}
			if b > a {
				ocup = append(ocup, rangoMin{a, b})
			}
		}
	}
	ocup = fusionar(ocup)

	espacios := make([]Espacio, 0)
	for _, h := range datos.Horarios {
		if h.DiaSemana != isoDow || h.VigenteDesde > fechaStr {
			continue
		}
		if h.VigenteHasta != "" && h.VigenteHasta < fechaStr {
			continue
		}
		for _, libre := range restar(rangoMin{h.MinutoInicio, h.MinutoFin}, ocup) {
			// Rejilla de `paso` minutos alineada a la medianoche local.
			k := ((libre.a + pasoMin - 1) / pasoMin) * pasoMin
			for ; k+duracionMin <= libre.b; k += pasoMin {
				inicio := dia.Add(time.Duration(k) * time.Minute)
				if !inicio.After(ahora) {
					continue // disponibilidad hacia adelante (RF6)
				}
				espacios = append(espacios, Espacio{
					Inicio:    inicio,
					Fin:       inicio.Add(time.Duration(duracionMin) * time.Minute),
					HoraLocal: fmt.Sprintf("%02d:%02d", k/60, k%60),
				})
			}
		}
	}
	sort.Slice(espacios, func(i, j int) bool { return espacios[i].Inicio.Before(espacios[j].Inicio) })
	return espacios
}

// filtrarEspaciosFuturos descarta intervalos cuyo inicio ya no es futuro.
// El Snapshot de Redis se calculó con el reloj de ese momento; AgendaVersion
// no avanza solo porque pasó el tiempo, así que RF7 vuelve a filtrar al responder.
func filtrarEspaciosFuturos(espacios []Espacio, ahora time.Time) []Espacio {
	out := make([]Espacio, 0, len(espacios))
	for _, e := range espacios {
		if e.Inicio.After(ahora) {
			out = append(out, e)
		}
	}
	return out
}

// minutosHoraTexto convierte el texto de una columna time ("08:00:00") en
// minutos desde la medianoche y segundos.
func minutosHoraTexto(s string) (minutos, segundos int, ok bool) {
	parts := strings.Split(s, ":")
	if len(parts) < 2 {
		return 0, 0, false
	}
	h, err := strconv.Atoi(parts[0])
	m, err2 := strconv.Atoi(parts[1])
	if err != nil || err2 != nil {
		return 0, 0, false
	}
	if len(parts) == 3 {
		if seg, err3 := strconv.Atoi(parts[2]); err3 == nil {
			segundos = seg
		}
	}
	return h*60 + m, segundos, true
}

// fusionar ordena y une rangos solapados.
func fusionar(in []rangoMin) []rangoMin {
	if len(in) == 0 {
		return nil
	}
	sort.Slice(in, func(i, j int) bool { return in[i].a < in[j].a })
	out := []rangoMin{in[0]}
	for _, r := range in[1:] {
		last := &out[len(out)-1]
		if r.a <= last.b {
			if r.b > last.b {
				last.b = r.b
			}
			continue
		}
		out = append(out, r)
	}
	return out
}

// restar devuelve las partes de r no cubiertas por ocup (ya fusionados).
func restar(r rangoMin, ocup []rangoMin) []rangoMin {
	out := make([]rangoMin, 0, 2)
	cur := r.a
	for _, o := range ocup {
		if o.b <= cur {
			continue
		}
		if o.a >= r.b {
			break
		}
		if o.a > cur {
			fin := o.a
			if fin > r.b {
				fin = r.b
			}
			out = append(out, rangoMin{cur, fin})
		}
		if o.b > cur {
			cur = o.b
		}
		if cur >= r.b {
			return out
		}
	}
	if cur < r.b {
		out = append(out, rangoMin{cur, r.b})
	}
	return out
}

// nowFn hace el reloj inyectable en tests.
var nowFn = time.Now

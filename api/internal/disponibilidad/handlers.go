package disponibilidad

import (
	"errors"
	"fmt"
	"net/http"
	"strconv"
	"time"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/platform/availabilitycache"
	"medicitas/api/internal/platform/httpx"
)

// --- Handlers ---

// DisponibilidadFecha agrupa la disponibilidad de un día (RF8).
type DisponibilidadFecha struct {
	Fecha         string                      `json:"fecha"`
	Profesionales []DisponibilidadProfesional `json:"profesionales"`
}

// DisponibilidadProfesional son los espacios de un profesional en una fecha.
type DisponibilidadProfesional struct {
	ProfesionalID string    `json:"profesionalId"`
	IdpSub        string    `json:"idpSub"`
	Especialidad  string    `json:"especialidad"`
	Espacios      []Espacio `json:"espacios"`
}

// resolverDisponibilidad carga clínica (I5), zona, servicio y parámetros
// comunes de RF7/RF8. Devuelve ok=false si ya respondió error.
func resolverDisponibilidad(c *gin.Context, servicioID string) (
	clinica, zona string, loc *time.Location, duracion, paso int, ok bool) {
	if disponibilidadStore == nil {
		c.JSON(http.StatusServiceUnavailable, gin.H{"error": "servicio de disponibilidad no disponible"})
		return
	}
	clinica, okClinica := identidad.ClinicaFromContext(c, false, "")
	if !okClinica {
		return
	}

	zona, err := disponibilidadStore.ZonaHoraria(c.Request.Context(), clinica)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo resolver la zona horaria de la clínica"})
		return
	}
	loc, err = time.LoadLocation(zona)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "la zona horaria de la clínica no es válida"})
		return
	}

	paso = pasoDispoDefault
	if v := c.Query("pasoMinutos"); v != "" {
		n, convErr := strconv.Atoi(v)
		if convErr != nil || n < pasoDispoMin || n > pasoDispoMax {
			c.JSON(http.StatusBadRequest, gin.H{"error": errPasoDispoInvalido.Error()})
			return
		}
		paso = n
	}

	duracion, activo, err := disponibilidadStore.ServicioDispo(c.Request.Context(), clinica, servicioID)
	switch {
	case errors.Is(err, errServicioDispoFuera):
		c.JSON(http.StatusNotFound, gin.H{"error": errServicioDispoFuera.Error()})
		return
	case err != nil:
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo consultar el servicio"})
		return
	}
	if !activo {
		c.JSON(http.StatusBadRequest, gin.H{"error": errServicioDispoInactivo.Error()})
		return
	}
	ok = true
	return clinica, zona, loc, duracion, paso, ok
}

// listDisponibilidadProfesional maneja GET /profesionales/:id/disponibilidad (RF7).
//
// Query: fecha=YYYY-MM-DD (obligatoria), servicioId (obligatorio: la duración
// viene del servicio, I4), pasoMinutos (opcional, 5–120, por defecto 30).
//
// Etapa 6: el cálculo pasa por availabilitycache.GetOrLoad cuando la caché
// está habilitada; si Redis no responde o el Snapshot no se puede validar, se
// calcula directamente desde PostgreSQL.
func listDisponibilidadProfesional(c *gin.Context) {
	profesionalID := c.Param("id")
	servicioID := c.Query("servicioId")
	if servicioID == "" {
		c.JSON(http.StatusBadRequest, gin.H{"error": "solicitud inválida", "detalles": []string{"servicioId es obligatorio"}})
		return
	}
	fechaStr := c.Query("fecha")
	if !httpx.FechaRe.MatchString(fechaStr) {
		c.JSON(http.StatusBadRequest, gin.H{"error": errFechaDispoInvalida.Error()})
		return
	}

	clinica, okClinica := identidad.ClinicaFromContext(c, false, "")
	if !okClinica {
		return
	}

	paso := pasoDispoDefault
	if v := c.Query("pasoMinutos"); v != "" {
		n, convErr := strconv.Atoi(v)
		if convErr != nil || n < pasoDispoMin || n > pasoDispoMax {
			c.JSON(http.StatusBadRequest, gin.H{"error": errPasoDispoInvalido.Error()})
			return
		}
		paso = n
	}

	if disponibilidadStore == nil || loaderDisponibilidad == nil {
		c.JSON(http.StatusServiceUnavailable, gin.H{"error": "servicio de disponibilidad no disponible"})
		return
	}

	req := availabilitycache.Request{
		ClinicaID:     clinica,
		ProfesionalID: profesionalID,
		ServicioID:    servicioID,
		Fecha:         fechaStr,
		PasoMinutos:   paso,
	}

	ctx := c.Request.Context()
	var snapshot availabilitycache.Snapshot
	var loadErr error

	if activa := Cache(); activa != nil {
		result, err := activa.GetOrLoad(ctx, req, loaderDisponibilidad.Load)
		if err != nil {
			loadErr = err
		} else {
			if result.CacheErr != nil && errors.Is(result.CacheErr, availabilitycache.ErrStaleSnapshot) {
				c.JSON(http.StatusServiceUnavailable, gin.H{"error": "disponibilidad temporalmente inconsistente, reintentar"})
				return
			}
			snapshot = result.Snapshot
		}
	} else {
		snapshot, loadErr = loaderDisponibilidad.Load(ctx, req)
	}

	if loadErr != nil {
		switch {
		case errors.Is(loadErr, availabilitycache.ErrInvalidRequest):
			c.JSON(http.StatusBadRequest, gin.H{"error": loadErr.Error()})
		case errors.Is(loadErr, errServicioDispoFuera):
			c.JSON(http.StatusNotFound, gin.H{"error": errServicioDispoFuera.Error()})
		case errors.Is(loadErr, errServicioDispoInactivo):
			c.JSON(http.StatusBadRequest, gin.H{"error": errServicioDispoInactivo.Error()})
		case errors.Is(loadErr, errProfesionalDispoFuera):
			c.JSON(http.StatusNotFound, gin.H{"error": errProfesionalDispoFuera.Error()})
		case errors.Is(loadErr, errProfesionalDispoInactivo):
			c.JSON(http.StatusBadRequest, gin.H{"error": errProfesionalDispoInactivo.Error()})
		case errors.Is(loadErr, errProfesionalSinServicio):
			c.JSON(http.StatusBadRequest, gin.H{"error": errProfesionalSinServicio.Error()})
		case errors.Is(loadErr, errFechaDispoInvalida):
			c.JSON(http.StatusBadRequest, gin.H{"error": errFechaDispoInvalida.Error()})
		default:
			c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo calcular la disponibilidad"})
		}
		return
	}

	loc, err := time.LoadLocation(snapshot.ZonaHoraria)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "zona horaria de la clínica no es válida"})
		return
	}
	fecha, _ := time.ParseInLocation("2006-01-02", snapshot.Fecha, loc)
	dia := time.Date(fecha.Year(), fecha.Month(), fecha.Day(), 0, 0, 0, 0, loc)

	espacios := make([]Espacio, len(snapshot.Espacios))
	for i, slot := range snapshot.Espacios {
		inicioLocal := slot.Inicio.In(loc)
		k := int(inicioLocal.Sub(dia) / time.Minute)
		espacios[i] = Espacio{
			Inicio:    inicioLocal,
			Fin:       slot.Fin.In(loc),
			HoraLocal: fmt.Sprintf("%02d:%02d", k/60, k%60),
		}
	}
	espacios = filtrarEspaciosFuturos(espacios, nowFn())
	if espacios == nil {
		espacios = []Espacio{}
	}

	c.JSON(http.StatusOK, gin.H{
		"clinicaIdentificador": clinica,
		"profesionalId":        profesionalID,
		"servicioId":           servicioID,
		"fecha":                fechaStr,
		"zonaHoraria":          snapshot.ZonaHoraria,
		"duracionMinutos":      snapshot.DuracionMinutos,
		"pasoMinutos":          snapshot.PasoMinutos,
		"espacios":             espacios,
	})
}

// listDisponibilidadServicio maneja GET /servicios/:id/disponibilidad (RF8).
//
// Query: desde=YYYY-MM-DD, hasta=YYYY-MM-DD (ambas obligatorias, hasta 62
// días), pasoMinutos (opcional). Devuelve solo las fechas en las que algún
// profesional habilitado tiene al menos un espacio.
func listDisponibilidadServicio(c *gin.Context) {
	servicioID := c.Param("id")
	desdeStr, hastaStr := c.Query("desde"), c.Query("hasta")
	if !httpx.FechaRe.MatchString(desdeStr) || !httpx.FechaRe.MatchString(hastaStr) {
		c.JSON(http.StatusBadRequest, gin.H{"error": errFechaDispoInvalida.Error()})
		return
	}

	clinica, zona, loc, duracion, paso, ok := resolverDisponibilidad(c, servicioID)
	if !ok {
		return
	}

	desde, err := time.ParseInLocation("2006-01-02", desdeStr, loc)
	if err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": errFechaDispoInvalida.Error()})
		return
	}
	hasta, err := time.ParseInLocation("2006-01-02", hastaStr, loc)
	if err != nil || hasta.Before(desde) {
		c.JSON(http.StatusBadRequest, gin.H{"error": errRangoDispoInvalido.Error()})
		return
	}
	dias := int(hasta.Sub(desde)/(24*time.Hour)) + 1
	if dias > rangoDispoMaxDias {
		c.JSON(http.StatusBadRequest, gin.H{"error": errRangoDispoInvalido.Error()})
		return
	}

	profs, err := disponibilidadStore.ProfesionalesDelServicio(c.Request.Context(), clinica, servicioID)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudieron consultar los profesionales del servicio"})
		return
	}

	now := nowFn()
	fechas := make([]DisponibilidadFecha, 0)
	for d := 0; d < dias; d++ {
		fecha := desde.AddDate(0, 0, d)
		var conEspacios []DisponibilidadProfesional
		for _, prof := range profs {
			datos, err := disponibilidadStore.DatosAgenda(c.Request.Context(), clinica, prof.ID,
				fecha, fecha.AddDate(0, 0, 1))
			if err != nil {
				c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo calcular la disponibilidad"})
				return
			}
			espacios := espaciosDelDia(datos, fecha, loc, duracion, paso, now)
			if len(espacios) == 0 {
				continue
			}
			conEspacios = append(conEspacios, DisponibilidadProfesional{
				ProfesionalID: prof.ID,
				IdpSub:        prof.IdpSub,
				Especialidad:  prof.Especialidad,
				Espacios:      espacios,
			})
		}
		if len(conEspacios) > 0 {
			fechas = append(fechas, DisponibilidadFecha{
				Fecha:         fecha.Format("2006-01-02"),
				Profesionales: conEspacios,
			})
		}
	}

	c.JSON(http.StatusOK, gin.H{
		"clinicaIdentificador": clinica,
		"servicioId":           servicioID,
		"zonaHoraria":          zona,
		"duracionMinutos":      duracion,
		"pasoMinutos":          paso,
		"desde":                desdeStr,
		"hasta":                hastaStr,
		"disponibilidad":       fechas,
	})
}

package pacientes

// RF14: registrar/actualizar pacientes y contactos.
// RF16: historial de citas del paciente en su clínica.
//
// Lectura: OpPacientesLectura / OpHistorialPaciente.
// Escritura: OpPacientesEscritura (adm-clinica, recepcion).
// Tenant siempre desde DomainUser (I5).

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"strings"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/platform/audit"
	"medicitas/api/internal/platform/httpx"
)

var (
	errPacienteFueraDeClinica = errors.New("paciente no encontrado en la clínica")
	errPacienteDuplicado      = errors.New("ya existe un paciente con esa identificación en la clínica")
	errPacienteDatosInvalidos = errors.New("datos de paciente inválidos")
	errContactoFueraDeClinica = errors.New("contacto no encontrado en la clínica")
	errContactoTipoInvalido   = errors.New("tipo de contacto inválido")
	errContactoDatosInvalidos = errors.New("datos de contacto inválidos")
	errContactoPrincipalDup   = errors.New("ya hay un contacto principal activo de ese tipo")
)

// Patient es la proyección de "Paciente".
type Patient struct {
	ID              string           `json:"id"`
	Identificacion  string           `json:"identificacion"`
	Nombre          string           `json:"nombre"`
	FechaNacimiento string           `json:"fechaNacimiento"`
	Activo          bool             `json:"activo"`
	Contactos       []PatientContact `json:"contactos,omitempty"`
}

// PatientContact es la proyección de "ContactoPaciente".
type PatientContact struct {
	ID          string `json:"id"`
	PacienteID  string `json:"pacienteId"`
	TipoCodigo  string `json:"tipoCodigo"`
	TipoNombre  string `json:"tipoNombre"`
	Valor       string `json:"valor"`
	EsPrincipal bool   `json:"esPrincipal"`
	Activo      bool   `json:"activo"`
}

// PatientAppointment es una cita del historial (RF16).
type PatientAppointment struct {
	ID              string `json:"id"`
	Inicio          string `json:"inicio"`
	Fin             string `json:"fin"`
	Estado          string `json:"estado"`
	ProfesionalID   string `json:"profesionalId"`
	ServicioID      string `json:"servicioId"`
	DuracionMinutos int    `json:"duracionMinutos"`
}

// ContactInput es la entrada de un contacto al crear/actualizar.
type ContactInput struct {
	TipoCodigo  string `json:"tipoCodigo"`
	Valor       string `json:"valor"`
	EsPrincipal bool   `json:"esPrincipal"`
}

// PatientStore abstrae pacientes/contactos/historial.
//
// Las escrituras que tocan datos de contacto reciben el audit.Actor y registran
// su evento de RF18 en la MISMA transacción que el hecho.
type PatientStore interface {
	ListActiveByClinicaIdentificador(ctx context.Context, clinicaIdentificador string) ([]Patient, error)
	GetPaciente(ctx context.Context, clinicaIdent, id string) (Patient, error)
	CreatePaciente(ctx context.Context, clinicaIdent, identificacion, nombre, fechaNac string, contactos []ContactInput, actor audit.Actor) (Patient, error)
	UpdatePaciente(ctx context.Context, clinicaIdent, id string, patch PatientPatch) (Patient, error)
	CreateContacto(ctx context.Context, clinicaIdent, pacienteID string, in ContactInput, actor audit.Actor) (PatientContact, error)
	UpdateContacto(ctx context.Context, clinicaIdent, contactoID string, patch ContactPatch, actor audit.Actor) (PatientContact, error)
	ListCitasByPaciente(ctx context.Context, clinicaIdent, pacienteID string) ([]PatientAppointment, error)
}

// PatientPatch campos opcionales de PATCH /pacientes/:id.
type PatientPatch struct {
	Identificacion  *string
	Nombre          *string
	FechaNacimiento *string
	Activo          *bool
}

// ContactPatch campos opcionales de PATCH /contactos/:id.
type ContactPatch struct {
	Valor       *string
	EsPrincipal *bool
	Activo      *bool
}

var patientStore PatientStore

// --- Handlers ---

func listPacientes(c *gin.Context) {
	clinica, ok := identidad.ClinicaFromContext(c, patientStore == nil, "almacén de pacientes no disponible")
	if !ok {
		return
	}
	pacientes, err := patientStore.ListActiveByClinicaIdentificador(c.Request.Context(), clinica)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudieron listar pacientes"})
		return
	}
	c.JSON(http.StatusOK, gin.H{
		"clinicaIdentificador": clinica,
		"pacientes":            pacientes,
	})
}

type createPacienteRequest struct {
	Identificacion  string         `json:"identificacion"`
	Nombre          string         `json:"nombre"`
	FechaNacimiento string         `json:"fechaNacimiento"`
	Contactos       []ContactInput `json:"contactos"`
}

func (r *createPacienteRequest) validate() []string {
	var errs []string
	if strings.TrimSpace(r.Identificacion) == "" {
		errs = append(errs, "identificacion es obligatoria")
	}
	if strings.TrimSpace(r.Nombre) == "" {
		errs = append(errs, "nombre es obligatorio")
	}
	if !httpx.FechaRe.MatchString(r.FechaNacimiento) {
		errs = append(errs, "fechaNacimiento debe ser YYYY-MM-DD")
	}
	for i, ct := range r.Contactos {
		if ct.TipoCodigo != "telefono" && ct.TipoCodigo != "email" && ct.TipoCodigo != "direccion" {
			errs = append(errs, fmt.Sprintf("contactos[%d].tipoCodigo inválido", i))
		}
		if strings.TrimSpace(ct.Valor) == "" {
			errs = append(errs, fmt.Sprintf("contactos[%d].valor es obligatorio", i))
		}
	}
	return errs
}

func createPaciente(c *gin.Context) {
	clinica, ok := identidad.ClinicaFromContext(c, patientStore == nil, "almacén de pacientes no disponible")
	if !ok {
		return
	}
	var req createPacienteRequest
	if !httpx.BindJSON(c, &req) {
		return
	}
	if errs := req.validate(); len(errs) > 0 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "solicitud inválida", "detalles": errs})
		return
	}
	p, err := patientStore.CreatePaciente(c.Request.Context(), clinica,
		strings.TrimSpace(req.Identificacion), strings.TrimSpace(req.Nombre), req.FechaNacimiento, req.Contactos,
		audit.ActorFromContext(c))
	switch {
	case errors.Is(err, errPacienteDuplicado):
		c.JSON(http.StatusConflict, gin.H{"error": err.Error()})
	case errors.Is(err, errPacienteDatosInvalidos), errors.Is(err, errContactoTipoInvalido), errors.Is(err, errContactoDatosInvalidos):
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
	case errors.Is(err, errContactoPrincipalDup):
		c.JSON(http.StatusConflict, gin.H{"error": err.Error()})
	case err != nil:
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo crear el paciente"})
	default:
		c.JSON(http.StatusCreated, gin.H{"clinicaIdentificador": clinica, "paciente": p})
	}
}

func getPaciente(c *gin.Context) {
	clinica, ok := identidad.ClinicaFromContext(c, patientStore == nil, "almacén de pacientes no disponible")
	if !ok {
		return
	}
	p, err := patientStore.GetPaciente(c.Request.Context(), clinica, c.Param("id"))
	switch {
	case errors.Is(err, errPacienteFueraDeClinica):
		c.JSON(http.StatusNotFound, gin.H{"error": err.Error()})
		return
	case err != nil:
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo obtener el paciente"})
		return
	}

	// RF18: la respuesta incluye datos de contacto; la lectura se registra
	// antes de responder y sin rastro no se sirve el dato.
	if audit.CurrentRecorder() == nil {
		c.JSON(http.StatusServiceUnavailable, gin.H{"error": "bitácora no disponible"})
		return
	}
	if err := audit.CurrentRecorder().Registrar(c.Request.Context(), clinica, audit.ActorFromContext(c), audit.Evento{
		Accion:     audit.AccionLectura,
		Entidad:    audit.EntidadContactoPaciente,
		PacienteID: p.ID,
		Metadata:   map[string]any{"contactos": len(p.Contactos)},
	}); err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo registrar el acceso en la bitácora"})
		return
	}
	c.JSON(http.StatusOK, gin.H{"clinicaIdentificador": clinica, "paciente": p})
}

func updatePaciente(c *gin.Context) {
	clinica, ok := identidad.ClinicaFromContext(c, patientStore == nil, "almacén de pacientes no disponible")
	if !ok {
		return
	}
	var raw map[string]any
	if !httpx.BindJSON(c, &raw) {
		return
	}
	var patch PatientPatch
	var errs []string
	if v, ok := raw["identificacion"]; ok {
		s, ok := v.(string)
		if !ok || strings.TrimSpace(s) == "" {
			errs = append(errs, "identificacion inválida")
		} else {
			s = strings.TrimSpace(s)
			patch.Identificacion = &s
		}
	}
	if v, ok := raw["nombre"]; ok {
		s, ok := v.(string)
		if !ok || strings.TrimSpace(s) == "" {
			errs = append(errs, "nombre inválido")
		} else {
			s = strings.TrimSpace(s)
			patch.Nombre = &s
		}
	}
	if v, ok := raw["fechaNacimiento"]; ok {
		s, ok := v.(string)
		if !ok || !httpx.FechaRe.MatchString(s) {
			errs = append(errs, "fechaNacimiento debe ser YYYY-MM-DD")
		} else {
			patch.FechaNacimiento = &s
		}
	}
	if v, ok := raw["activo"]; ok {
		b, ok := v.(bool)
		if !ok {
			errs = append(errs, "activo debe ser boolean")
		} else {
			patch.Activo = &b
		}
	}
	if len(errs) > 0 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "solicitud inválida", "detalles": errs})
		return
	}
	if patch.Identificacion == nil && patch.Nombre == nil && patch.FechaNacimiento == nil && patch.Activo == nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "solicitud inválida", "detalles": []string{"debe indicar al menos un campo"}})
		return
	}
	p, err := patientStore.UpdatePaciente(c.Request.Context(), clinica, c.Param("id"), patch)
	switch {
	case errors.Is(err, errPacienteFueraDeClinica):
		c.JSON(http.StatusNotFound, gin.H{"error": err.Error()})
		return
	case errors.Is(err, errPacienteDuplicado):
		c.JSON(http.StatusConflict, gin.H{"error": err.Error()})
		return
	case errors.Is(err, errPacienteDatosInvalidos):
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
		return
	case err != nil:
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo actualizar el paciente"})
		return
	}

	// RF18: la respuesta incluye datos de contacto (aunque el PATCH no los
	// toque); la lectura se registra antes de responder.
	if audit.CurrentRecorder() == nil {
		c.JSON(http.StatusServiceUnavailable, gin.H{"error": "bitácora no disponible"})
		return
	}
	if err := audit.CurrentRecorder().Registrar(c.Request.Context(), clinica, audit.ActorFromContext(c), audit.Evento{
		Accion:     audit.AccionLectura,
		Entidad:    audit.EntidadContactoPaciente,
		PacienteID: p.ID,
		Metadata:   map[string]any{"contactos": len(p.Contactos), "origen": "actualizacion_paciente"},
	}); err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo registrar el acceso en la bitácora"})
		return
	}
	c.JSON(http.StatusOK, gin.H{"clinicaIdentificador": clinica, "paciente": p})
}

func createContacto(c *gin.Context) {
	clinica, ok := identidad.ClinicaFromContext(c, patientStore == nil, "almacén de pacientes no disponible")
	if !ok {
		return
	}
	var in ContactInput
	if !httpx.BindJSON(c, &in) {
		return
	}
	var errs []string
	if in.TipoCodigo != "telefono" && in.TipoCodigo != "email" && in.TipoCodigo != "direccion" {
		errs = append(errs, "tipoCodigo inválido")
	}
	if strings.TrimSpace(in.Valor) == "" {
		errs = append(errs, "valor es obligatorio")
	}
	if len(errs) > 0 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "solicitud inválida", "detalles": errs})
		return
	}
	in.Valor = strings.TrimSpace(in.Valor)
	ct, err := patientStore.CreateContacto(c.Request.Context(), clinica, c.Param("id"), in, audit.ActorFromContext(c))
	switch {
	case errors.Is(err, errPacienteFueraDeClinica):
		c.JSON(http.StatusNotFound, gin.H{"error": err.Error()})
	case errors.Is(err, errContactoTipoInvalido), errors.Is(err, errContactoDatosInvalidos):
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
	case errors.Is(err, errContactoPrincipalDup):
		c.JSON(http.StatusConflict, gin.H{"error": err.Error()})
	case err != nil:
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo crear el contacto"})
	default:
		c.JSON(http.StatusCreated, gin.H{"clinicaIdentificador": clinica, "contacto": ct})
	}
}

func updateContacto(c *gin.Context) {
	clinica, ok := identidad.ClinicaFromContext(c, patientStore == nil, "almacén de pacientes no disponible")
	if !ok {
		return
	}
	var raw map[string]any
	if !httpx.BindJSON(c, &raw) {
		return
	}
	var patch ContactPatch
	var errs []string
	if v, ok := raw["valor"]; ok {
		s, ok := v.(string)
		if !ok || strings.TrimSpace(s) == "" {
			errs = append(errs, "valor inválido")
		} else {
			s = strings.TrimSpace(s)
			patch.Valor = &s
		}
	}
	if v, ok := raw["esPrincipal"]; ok {
		b, ok := v.(bool)
		if !ok {
			errs = append(errs, "esPrincipal debe ser boolean")
		} else {
			patch.EsPrincipal = &b
		}
	}
	if v, ok := raw["activo"]; ok {
		b, ok := v.(bool)
		if !ok {
			errs = append(errs, "activo debe ser boolean")
		} else {
			patch.Activo = &b
		}
	}
	if len(errs) > 0 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "solicitud inválida", "detalles": errs})
		return
	}
	if patch.Valor == nil && patch.EsPrincipal == nil && patch.Activo == nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "solicitud inválida", "detalles": []string{"debe indicar al menos un campo"}})
		return
	}
	ct, err := patientStore.UpdateContacto(c.Request.Context(), clinica, c.Param("id"), patch, audit.ActorFromContext(c))
	switch {
	case errors.Is(err, errContactoFueraDeClinica):
		c.JSON(http.StatusNotFound, gin.H{"error": err.Error()})
	case errors.Is(err, errContactoDatosInvalidos):
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
	case errors.Is(err, errContactoPrincipalDup):
		c.JSON(http.StatusConflict, gin.H{"error": err.Error()})
	case err != nil:
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo actualizar el contacto"})
	default:
		c.JSON(http.StatusOK, gin.H{"clinicaIdentificador": clinica, "contacto": ct})
	}
}

func listPacienteCitas(c *gin.Context) {
	clinica, ok := identidad.ClinicaFromContext(c, patientStore == nil, "almacén de pacientes no disponible")
	if !ok {
		return
	}
	citas, err := patientStore.ListCitasByPaciente(c.Request.Context(), clinica, c.Param("id"))
	switch {
	case errors.Is(err, errPacienteFueraDeClinica):
		c.JSON(http.StatusNotFound, gin.H{"error": err.Error()})
	case err != nil:
		c.JSON(http.StatusInternalServerError, gin.H{"error": "no se pudo listar el historial"})
	default:
		c.JSON(http.StatusOK, gin.H{
			"clinicaIdentificador": clinica,
			"pacienteId":           c.Param("id"),
			"citas":                citas,
		})
	}
}

package pacientes

// Pruebas de la captura de auditoría en la lectura y escritura de datos de
// paciente (RF18). El módulo de pacientes escribe en la bitácora; aquí se
// comprueba que la lectura también deja rastro y que, sin rastro, el dato no
// se sirve.

import (
	"errors"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"

	"medicitas/api/internal/auditoria"
	"medicitas/api/internal/permisos"
	"medicitas/api/internal/testsupport"
)

// --- RF18: captura en los puntos de contacto ---

// setupAuditPacientesTestEnv arma el router de pacientes con el store de
// bitácora inyectado.
func setupAuditPacientesTestEnv(t *testing.T, srvURL string, audit auditoria.AuditStore, pacientes PatientStore, users map[string]identidad.DomainUser) *gin.Engine {
	t.Helper()
	r := setupPacientesWriteEnv(t, srvURL, pacientes, users)
	prev := auditoria.CurrentStore()
	auditoria.SetStore(audit)
	t.Cleanup(func() { auditoria.SetStore(prev) })
	return r
}

func TestGetPacienteAuditaLectura(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	store := &fakePatientStore{byID: map[string]Patient{
		"p1": {ID: "p1", Identificacion: "1-1", Nombre: "Ana",
			Contactos: []PatientContact{{ID: "c1", PacienteID: "p1", TipoCodigo: "telefono"}}},
	}}
	spy := &testsupport.FakeAuditStore{}
	r := setupAuditPacientesTestEnv(t, srv.URL, spy, store, testsupport.AdmClinicaUser())

	code, w := testsupport.DoGet(t, r, "/pacientes/p1", mintAdm(t, tk))
	if code != http.StatusOK {
		t.Fatalf("status=%d body=%s", code, w.Body.String())
	}
	if len(spy.Eventos) != 1 {
		t.Fatalf("eventos = %+v", spy.Eventos)
	}
	ev := spy.Eventos[0]
	if ev.Accion != auditoria.AccionLectura || ev.Entidad != auditoria.EntidadContactoPaciente || ev.PacienteID != "p1" {
		t.Fatalf("evento = %+v", ev)
	}
	if ev.Metadata["contactos"] != 1 {
		t.Fatalf("metadata = %+v", ev.Metadata)
	}
	// El actor viene del contexto autenticado, no del cliente.
	if len(spy.Actores) != 1 || spy.Actores[0].IdpSub != "test-user" || spy.Actores[0].UsuarioID != "u-adm" {
		t.Fatalf("actor = %+v", spy.Actores)
	}
	// Nunca se guarda el valor del contacto en la bitácora.
	if contains(w.Body.String(), `"valor"`) && ev.Metadata["valor"] != nil {
		t.Fatalf("la metadata contiene valores sensibles: %+v", ev.Metadata)
	}
}

func TestGetPacienteSinRastroNoSirve(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	store := &fakePatientStore{byID: map[string]Patient{"p1": {ID: "p1"}}}

	// Sin bitácora disponible: 503 y sin datos.
	r := setupAuditPacientesTestEnv(t, srv.URL, nil, store, testsupport.AdmClinicaUser())
	if code, _ := testsupport.DoGet(t, r, "/pacientes/p1", mintAdm(t, tk)); code != http.StatusServiceUnavailable {
		t.Fatalf("status=%d, want 503", code)
	}

	// Falla el registro: 500 y sin datos (fail-closed).
	spy := &testsupport.FakeAuditStore{RegErr: errors.New("boom")}
	r = setupAuditPacientesTestEnv(t, srv.URL, spy, store, testsupport.AdmClinicaUser())
	code, w := testsupport.DoGet(t, r, "/pacientes/p1", mintAdm(t, tk))
	if code != http.StatusInternalServerError {
		t.Fatalf("status=%d, want 500", code)
	}
	if contains(w.Body.String(), "paciente") {
		t.Fatalf("se sirvió el dato sin rastro: %s", w.Body.String())
	}
}

func TestGetPacienteFueraNoAudita(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	store := &fakePatientStore{byID: map[string]Patient{}}
	spy := &testsupport.FakeAuditStore{}
	r := setupAuditPacientesTestEnv(t, srv.URL, spy, store, testsupport.AdmClinicaUser())

	if code, _ := testsupport.DoGet(t, r, "/pacientes/missing", mintAdm(t, tk)); code != http.StatusNotFound {
		t.Fatalf("status=%d, want 404", code)
	}
	if len(spy.Eventos) != 0 {
		t.Fatalf("se audita un 404: %+v", spy.Eventos)
	}
}

func TestEscriturasRecibenElActor(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	store := &fakePatientStore{byID: map[string]Patient{
		"p1": {ID: "p1", Identificacion: "1-1", Nombre: "Ana"},
	}}
	spy := &testsupport.FakeAuditStore{}
	r := setupAuditPacientesTestEnv(t, srv.URL, spy, store, testsupport.AdmClinicaUser())

	code, _ := testsupport.DoJSON(t, r, http.MethodPost, "/pacientes", mintAdm(t, tk),
		`{"identificacion":"9-9","nombre":"Nuevo","fechaNacimiento":"1990-01-01",
		  "contactos":[{"tipoCodigo":"telefono","valor":"8888"}]}`)
	if code != http.StatusCreated {
		t.Fatalf("status=%d", code)
	}
	// El store de escritura recibe el actor auditable del contexto.
	if store.lastActor.IdpSub != "test-user" || store.lastActor.UsuarioID != "u-adm" {
		t.Fatalf("actor = %+v", store.lastActor)
	}
	if store.lastActor.RequestID == "" {
		t.Fatalf("falta requestId: %+v", store.lastActor)
	}

	// m-07: PATCH también entrega el actor al store (la bitácora va en su
	// transacción; el handler ya no audita después del cambio).
	store.lastActor = auditoria.Actor{}
	code, _ = testsupport.DoJSON(t, r, http.MethodPatch, "/pacientes/p1", mintAdm(t, tk),
		`{"nombre":"Renombrado"}`)
	if code != http.StatusOK {
		t.Fatalf("PATCH status=%d", code)
	}
	if store.lastActor.IdpSub != "test-user" || store.lastActor.UsuarioID != "u-adm" {
		t.Fatalf("actor PATCH = %+v", store.lastActor)
	}
}

// mintAdm emite un token de administrador de clínica.
func mintAdm(t *testing.T, tk *testsupport.Keys) string {
	t.Helper()
	return tk.Mint(testsupport.Issuer, time.Now().Add(time.Hour), true,
		[]string{permisos.RoleAdmClinica}, testsupport.Kid, "clinica-norte")
}

// contains indica si el cuerpo de la respuesta contiene el fragmento.
func contains(haystack, needle string) bool {
	return strings.Contains(haystack, needle)
}

package notas

// Tests unitarios de RF15: nota clínica con stores falsos. Sin Docker.
//
// Cubren la matriz (solo profesional), la propiedad ("solo el profesional que
// atendió"), la máquina de estados (solo cita atendida), la duplicación y la
// auditoría de lectura/escritura (RF18).

import (
	"context"
	"errors"
	"net/http"
	"strings"
	"testing"
	"time"
	"github.com/gin-gonic/gin"
	"medicitas/api/internal/testsupport"

	"medicitas/api/internal/auditoria"
	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
	"medicitas/api/internal/platform/postgres"
)

// --- Store falso ---

type fakeNotaStore struct {
	cita         CitaNotaInfo
	citaErr      error
	profID       string
	profErr      error
	nota         NotaClinica
	notaErr      error
	createErr    error
	gotClinica     string
	gotCitaID    string
	gotProfID    string
	gotContenido string
	gotActor     auditoria.Actor
}

func (f *fakeNotaStore) CitaParaNota(_ context.Context, clinicaIdent, citaID string) (CitaNotaInfo, error) {
	f.gotClinica = clinicaIdent
	f.gotCitaID = citaID
	if f.citaErr != nil {
		return CitaNotaInfo{}, f.citaErr
	}
	return f.cita, nil
}

func (f *fakeNotaStore) ProfesionalDeUsuario(_ context.Context, _, _ string) (string, error) {
	if f.profErr != nil {
		return "", f.profErr
	}
	return f.profID, nil
}

func (f *fakeNotaStore) CreateNota(_ context.Context, clinicaIdent, citaID, profesionalID, contenido string, actor auditoria.Actor) (NotaClinica, error) {
	f.gotClinica = clinicaIdent
	f.gotCitaID = citaID
	f.gotProfID = profesionalID
	f.gotContenido = contenido
	f.gotActor = actor
	if f.createErr != nil {
		return NotaClinica{}, f.createErr
	}
	return f.nota, nil
}

func (f *fakeNotaStore) GetNota(_ context.Context, clinicaIdent, citaID string) (NotaClinica, error) {
	f.gotClinica = clinicaIdent
	f.gotCitaID = citaID
	if f.notaErr != nil {
		return NotaClinica{}, f.notaErr
	}
	return f.nota, nil
}

// setupNotasTestEnv arma el router con stores falsos de notas y bitácora.
func setupNotasTestEnv(t *testing.T, srvURL string, notas NotaStore, audit auditoria.AuditStore, users map[string]identidad.DomainUser) *gin.Engine {
	t.Helper()
	testsupport.WithIssuer(t, srvURL)
	t.Cleanup(postgres.SetPingFunc(func(context.Context) error { return nil }))
	prevUsers := identidad.CurrentUserStore()
	identidad.SetUserStore(&testsupport.FakeUserStore{BySub: users})
	t.Cleanup(func() { identidad.SetUserStore(prevUsers) })
	prevNotas := notaStore
	notaStore = notas
	t.Cleanup(func() { notaStore = prevNotas })
	prevAudit := auditoria.CurrentStore()
	auditoria.SetStore(audit)
	t.Cleanup(func() { auditoria.SetStore(prevAudit) })
	gin.SetMode(gin.TestMode)
	return setupRouter()
}

func profUser() map[string]identidad.DomainUser {
	clinica := "clinica-norte"
	return map[string]identidad.DomainUser{
		"test-user": {
			UsuarioID: "u-prof", IdpSub: "test-user", Activo: true,
			ClinicaIdentificador: &clinica, RolCodigo: "profesional",
		},
	}
}

var citaAtendidaPropia = CitaNotaInfo{
	ID: "c1", ProfesionalID: "prof-1", PacienteID: "p1", Estado: "atendida",
}

// --- RF15: creación ---

func TestCreateNotaOK(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	notas := &fakeNotaStore{
		cita:   citaAtendidaPropia,
		profID: "prof-1",
		nota:   NotaClinica{ID: "n1", CitaID: "c1", ProfesionalID: "prof-1", Contenido: "evolución", CreadoEn: time.Now()},
	}
	spy := &testsupport.FakeAuditStore{}
	r := setupNotasTestEnv(t, srv.URL, notas, spy, profUser())

	code, w := testsupport.DoJSON(t, r, http.MethodPost, "/citas/c1/nota", mintProf(t, tk),
		`{"contenido":"  evolución del paciente  "}`)
	if code != http.StatusCreated {
		t.Fatalf("status=%d body=%s", code, w.Body.String())
	}
	if notas.gotContenido != "evolución del paciente" {
		t.Fatalf("contenido = %q", notas.gotContenido)
	}
	if notas.gotProfID != "prof-1" || notas.gotCitaID != "c1" {
		t.Fatalf("args = %s %s", notas.gotProfID, notas.gotCitaID)
	}
	if notas.gotActor.IdpSub != "test-user" || notas.gotActor.UsuarioID != "u-prof" {
		t.Fatalf("actor = %+v", notas.gotActor)
	}
	// I5: la clínica viene del token.
	if notas.gotClinica != "clinica-norte" {
		t.Fatalf("clínica = %s", notas.gotClinica)
	}
}

func TestCreateNotaSoloProfesional403(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	notas := &fakeNotaStore{cita: citaAtendidaPropia, profID: "prof-1"}
	r := setupNotasTestEnv(t, srv.URL, notas, &testsupport.FakeAuditStore{}, testsupport.AdmClinicaUser())

	// Matriz RF17: permisos.OpNotaClinica solo profesional.
	code, _ := testsupport.DoJSON(t, r, http.MethodPost, "/citas/c1/nota", mintAdm(t, tk), `{"contenido":"x"}`)
	if code != http.StatusForbidden {
		t.Fatalf("adm-clinica = %d, want 403", code)
	}
}

func TestCreateNotaSoloPropia403(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	// La cita es de otro profesional.
	notas := &fakeNotaStore{
		cita:   CitaNotaInfo{ID: "c1", ProfesionalID: "prof-otro", PacienteID: "p1", Estado: "atendida"},
		profID: "prof-1",
	}
	r := setupNotasTestEnv(t, srv.URL, notas, &testsupport.FakeAuditStore{}, profUser())

	code, w := testsupport.DoJSON(t, r, http.MethodPost, "/citas/c1/nota", mintProf(t, tk), `{"contenido":"x"}`)
	if code != http.StatusForbidden {
		t.Fatalf("status=%d body=%s", code, w.Body.String())
	}
}

func TestCreateNotaUsuarioNoProfesional403(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	notas := &fakeNotaStore{cita: citaAtendidaPropia, profErr: errNotaSinProfesional}
	r := setupNotasTestEnv(t, srv.URL, notas, &testsupport.FakeAuditStore{}, profUser())

	if code, _ := testsupport.DoJSON(t, r, http.MethodPost, "/citas/c1/nota", mintProf(t, tk), `{"contenido":"x"}`); code != http.StatusForbidden {
		t.Fatalf("status=%d, want 403", code)
	}
}

func TestCreateNotaValidaciones(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	r := setupNotasTestEnv(t, srv.URL, &fakeNotaStore{}, &testsupport.FakeAuditStore{}, profUser())

	// Contenido vacío → 400.
	code, _ := testsupport.DoJSON(t, r, http.MethodPost, "/citas/c1/nota", mintProf(t, tk), `{"contenido":"   "}`)
	if code != http.StatusBadRequest {
		t.Fatalf("contenido vacío = %d, want 400", code)
	}

	// Cita ajena a la clínica → 404 (I5, sin filtrar existencia).
	notas := &fakeNotaStore{citaErr: errNotaCitaFuera}
	r = setupNotasTestEnv(t, srv.URL, notas, &testsupport.FakeAuditStore{}, profUser())
	code, _ = testsupport.DoJSON(t, r, http.MethodPost, "/citas/ajena/nota", mintProf(t, tk), `{"contenido":"x"}`)
	if code != http.StatusNotFound {
		t.Fatalf("cita ajena = %d, want 404", code)
	}

	// Cita no atendida → 409 (máquina de estados).
	notas = &fakeNotaStore{
		cita:   CitaNotaInfo{ID: "c1", ProfesionalID: "prof-1", PacienteID: "p1", Estado: "reservada"},
		profID: "prof-1",
	}
	r = setupNotasTestEnv(t, srv.URL, notas, &testsupport.FakeAuditStore{}, profUser())
	code, _ = testsupport.DoJSON(t, r, http.MethodPost, "/citas/c1/nota", mintProf(t, tk), `{"contenido":"x"}`)
	if code != http.StatusConflict {
		t.Fatalf("cita no atendida = %d, want 409", code)
	}

	// Nota duplicada → 409.
	notas = &fakeNotaStore{cita: citaAtendidaPropia, profID: "prof-1", createErr: errNotaYaExiste}
	r = setupNotasTestEnv(t, srv.URL, notas, &testsupport.FakeAuditStore{}, profUser())
	code, _ = testsupport.DoJSON(t, r, http.MethodPost, "/citas/c1/nota", mintProf(t, tk), `{"contenido":"x"}`)
	if code != http.StatusConflict {
		t.Fatalf("nota duplicada = %d, want 409", code)
	}
}

// --- RF15 + RF18: lectura ---

func TestGetNotaOKAuditaLectura(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	notas := &fakeNotaStore{
		cita:   citaAtendidaPropia,
		profID: "prof-1",
		nota:   NotaClinica{ID: "n1", CitaID: "c1", ProfesionalID: "prof-1", Contenido: "evolución"},
	}
	spy := &testsupport.FakeAuditStore{}
	r := setupNotasTestEnv(t, srv.URL, notas, spy, profUser())

	code, w := testsupport.DoGet(t, r, "/citas/c1/nota", mintProf(t, tk))
	if code != http.StatusOK {
		t.Fatalf("status=%d body=%s", code, w.Body.String())
	}
	if len(spy.Eventos) != 1 {
		t.Fatalf("eventos = %+v", spy.Eventos)
	}
	ev := spy.Eventos[0]
	if ev.Accion != auditoria.AccionLectura || ev.Entidad != auditoria.EntidadNotaClinica ||
		ev.EntidadID != "n1" || ev.PacienteID != "p1" {
		t.Fatalf("evento = %+v", ev)
	}
}

func TestGetNotaSinRastroNoSirve(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	notas := &fakeNotaStore{
		cita:   citaAtendidaPropia,
		profID: "prof-1",
		nota:   NotaClinica{ID: "n1", Contenido: "evolución"},
	}
	spy := &testsupport.FakeAuditStore{RegErr: errors.New("boom")}
	r := setupNotasTestEnv(t, srv.URL, notas, spy, profUser())

	code, w := testsupport.DoGet(t, r, "/citas/c1/nota", mintProf(t, tk))
	if code != http.StatusInternalServerError {
		t.Fatalf("status=%d, want 500", code)
	}
	if contains(w.Body.String(), "evolución") {
		t.Fatalf("se sirvió la nota sin rastro: %s", w.Body.String())
	}
}

func TestGetNotaNoExiste404SinAuditar(t *testing.T) {
	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	notas := &fakeNotaStore{cita: citaAtendidaPropia, profID: "prof-1", notaErr: errNotaNoExiste}
	spy := &testsupport.FakeAuditStore{}
	r := setupNotasTestEnv(t, srv.URL, notas, spy, profUser())

	if code, _ := testsupport.DoGet(t, r, "/citas/c1/nota", mintProf(t, tk)); code != http.StatusNotFound {
		t.Fatalf("status=%d, want 404", code)
	}
	if len(spy.Eventos) != 0 {
		t.Fatalf("se audita un 404: %+v", spy.Eventos)
	}
}

// mintProf emite un token de profesional.
func mintProf(t *testing.T, tk *testsupport.Keys) string {
	t.Helper()
	return tk.Mint(testsupport.Issuer, time.Now().Add(time.Hour), true,
		[]string{permisos.RoleProfesional}, testsupport.Kid, "clinica-norte")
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

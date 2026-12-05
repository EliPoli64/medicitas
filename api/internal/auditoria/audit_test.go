package auditoria

// Tests unitarios de RF19: bitácora con store falso. Sin Docker.
//
// La escritura atómica (mismo tx que el hecho) y la captura en los puntos de
// contacto (RF18) se verifican contra la pila real en las pruebas de
// integración de los módulos de notas y pacientes; aquí se prueba el contrato
// del handler de consulta: matriz, filtros, I5 y la política "sin rastro no
// se sirve".

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
	"medicitas/api/internal/platform/httpx"
	"medicitas/api/internal/testsupport/keys"
)

// --- Store falso ---

type fakeAuditStore struct {
	eventos    []Evento
	actores    []Actor
	regErr     error
	entradas   []BitacoraEntrada
	listarErr  error
	gotClinica string
	gotFiltro  BitacoraFiltro
}

func (f *fakeAuditStore) Registrar(_ context.Context, clinicaIdent string, actor Actor, evs ...Evento) error {
	if f.regErr != nil {
		return f.regErr
	}
	f.gotClinica = clinicaIdent
	for _, ev := range evs {
		f.eventos = append(f.eventos, ev)
		f.actores = append(f.actores, actor)
	}
	return nil
}

func (f *fakeAuditStore) Listar(_ context.Context, clinicaIdent string, filtro BitacoraFiltro) ([]BitacoraEntrada, error) {
	f.gotClinica = clinicaIdent
	f.gotFiltro = filtro
	if f.listarErr != nil {
		return nil, f.listarErr
	}
	if f.entradas == nil {
		return []BitacoraEntrada{}, nil
	}
	return f.entradas, nil
}

// --- Entorno de pruebas ---

// setupAuditTestEnv arma el router del módulo con el store falso de bitácora.
func setupAuditTestEnv(t *testing.T, srvURL string, audit AuditStore, users map[string]identidad.DomainUser) *gin.Engine {
	t.Helper()
	t.Cleanup(identidad.SetJWKSConfig("http://test/realms/medicitas", srvURL))

	prev := auditStore
	auditStore = audit
	t.Cleanup(func() { auditStore = prev })

	prevUsers := identidad.CurrentUserStore()
	identidad.SetUserStore(&fakeAuditUserStore{bySub: users})
	t.Cleanup(func() { identidad.SetUserStore(prevUsers) })

	gin.SetMode(gin.TestMode)
	r := gin.New()
	r.Use(httpx.RequestID())
	Register(r)
	return r
}

// fakeAuditUserStore resuelve el usuario de dominio desde el mapa de la prueba.
type fakeAuditUserStore struct {
	bySub map[string]identidad.DomainUser
}

func (f *fakeAuditUserStore) FindByIdpSub(_ context.Context, idpSub string) (identidad.DomainUser, error) {
	u, ok := f.bySub[idpSub]
	if !ok {
		return identidad.DomainUser{}, errUsuarioNoRegistrado
	}
	return u, nil
}

var errUsuarioNoRegistrado = errors.New("usuario no registrado")

// admClinicaUser es el administrador de clínica de las pruebas.
func admClinicaUser() map[string]identidad.DomainUser {
	clinica := "clinica-norte"
	return map[string]identidad.DomainUser{
		"test-user": {
			UsuarioID: "u-adm", IdpSub: "test-user", Activo: true,
			ClinicaIdentificador: &clinica, RolCodigo: "adm_clinica",
		},
	}
}

// doGet ejecuta una petición GET con token opcional.
func doGet(t *testing.T, r http.Handler, path, token string) (int, *httptest.ResponseRecorder) {
	t.Helper()
	req := httptest.NewRequest(http.MethodGet, path, nil)
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	return w.Code, w
}

// --- RF19: consulta de la bitácora ---

func TestListBitacoraOK(t *testing.T) {
	tk := keys.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	spy := &fakeAuditStore{entradas: []BitacoraEntrada{
		{ID: 2, Accion: "escritura", Entidad: "contacto_paciente", PacienteID: "00000000-0000-4000-8000-000000000009"},
	}}
	r := setupAuditTestEnv(t, srv.URL, spy, admClinicaUser())

	code, w := doGet(t, r,
		"/bitacora?usuarioId=00000000-0000-4000-8000-000000000002&pacienteId=00000000-0000-4000-8000-000000000009&desde=2026-11-01&hasta=2026-11-30&limit=50&clinicaId=clinica-sur",
		mintAdm(t, tk))
	if code != http.StatusOK {
		t.Fatalf("status=%d body=%s", code, w.Body.String())
	}
	// I5: la clínica viene del token; ?clinicaId= se ignora.
	if spy.gotClinica != "clinica-norte" {
		t.Fatalf("I5: clínica = %s", spy.gotClinica)
	}
	f := spy.gotFiltro
	if f.UsuarioID != "00000000-0000-4000-8000-000000000002" ||
		f.PacienteID != "00000000-0000-4000-8000-000000000009" ||
		f.Desde != "2026-11-01" || f.Hasta != "2026-11-30" || f.Limit != 50 {
		t.Fatalf("filtros = %+v", f)
	}
	if !strings.Contains(w.Body.String(), `"escritura"`) {
		t.Fatalf("body = %s", w.Body.String())
	}
}

func TestListBitacoraFiltrosInvalidos400(t *testing.T) {
	tk := keys.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	spy := &fakeAuditStore{}
	r := setupAuditTestEnv(t, srv.URL, spy, admClinicaUser())

	for nombre, query := range map[string]string{
		"usuarioId no uuid":  "/bitacora?usuarioId=abc",
		"pacienteId no uuid": "/bitacora?pacienteId=123",
		"desde inválido":     "/bitacora?desde=01-11-2026",
		"hasta inválido":     "/bitacora?hasta=ayer",
		"desde > hasta":      "/bitacora?desde=2026-11-30&hasta=2026-11-01",
		"limit excesivo":     "/bitacora?limit=501",
		"limit cero":         "/bitacora?limit=0",
		"limit no numérico":  "/bitacora?limit=abc",
	} {
		t.Run(nombre, func(t *testing.T) {
			code, _ := doGet(t, r, query, mintAdm(t, tk))
			if code != http.StatusBadRequest {
				t.Fatalf("status=%d", code)
			}
		})
	}
}

func TestListBitacoraMatriz403(t *testing.T) {
	tk := keys.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	spy := &fakeAuditStore{}
	r := setupAuditTestEnv(t, srv.URL, spy, admClinicaUser())

	// Matriz RF17: OpBitacora solo adm-clinica.
	tokRecep := tk.Mint("http://test/realms/medicitas", time.Now().Add(time.Hour), true, []string{permisos.RoleRecepcion}, "test-key", "clinica-norte")
	tokProf := tk.Mint("http://test/realms/medicitas", time.Now().Add(time.Hour), true, []string{permisos.RoleProfesional}, "test-key", "clinica-norte")
	tokPlat := tk.Mint("http://test/realms/medicitas", time.Now().Add(time.Hour), true, []string{permisos.RoleAdmPlataforma}, "test-key", "")
	for nombre, tok := range map[string]string{
		"recepcion":      tokRecep,
		"profesional":    tokProf,
		"adm-plataforma": tokPlat,
	} {
		t.Run(nombre, func(t *testing.T) {
			if code, _ := doGet(t, r, "/bitacora", tok); code != http.StatusForbidden {
				t.Fatalf("status=%d, want 403", code)
			}
		})
	}
	if code, _ := doGet(t, r, "/bitacora", ""); code != http.StatusUnauthorized {
		t.Fatalf("sin token = %d, want 401", code)
	}
}

func TestListBitacoraCaida503(t *testing.T) {
	tk := keys.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()

	r := setupAuditTestEnv(t, srv.URL, nil, admClinicaUser())
	if code, _ := doGet(t, r, "/bitacora", mintAdm(t, tk)); code != http.StatusServiceUnavailable {
		t.Fatalf("status=%d, want 503", code)
	}

	spy := &fakeAuditStore{listarErr: errors.New("boom")}
	r = setupAuditTestEnv(t, srv.URL, spy, admClinicaUser())
	if code, _ := doGet(t, r, "/bitacora", mintAdm(t, tk)); code != http.StatusInternalServerError {
		t.Fatalf("status=%d, want 500", code)
	}
}

// mintAdm emite un token de administrador de clínica.
func mintAdm(t *testing.T, tk *keys.Keys) string {
	t.Helper()
	return tk.Mint(keys.Issuer, time.Now().Add(time.Hour), true,
		[]string{permisos.RoleAdmClinica}, keys.Kid, "clinica-norte")
}

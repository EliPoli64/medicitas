package httpapi

// Pruebas del router completo: /health, /ready, /me y /permisos.

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
	"medicitas/api/internal/platform/postgres"
	"medicitas/api/internal/testsupport"
	"medicitas/api/internal/testsupport/keys"
)

func TestHealthReadyMePermisosRouter(t *testing.T) {
	tk := keys.NewKeys(t)
	srv := tk.JWKSServer(t)
	defer srv.Close()
	t.Cleanup(identidad.SetJWKSConfig(keys.Issuer, srv.URL))

	t.Cleanup(postgres.SetPingFunc(func(context.Context) error { return nil }))

	clinica := "clinica-norte"
	identidad.SetUserStore(&testsupport.FakeUserStore{BySub: map[string]identidad.DomainUser{
		"test-user": {
			UsuarioID:            "uuid-test",
			IdpSub:               "test-user",
			Activo:               true,
			ClinicaIdentificador: &clinica,
			RolCodigo:            "recepcion",
		},
	}})

	gin.SetMode(gin.TestMode)
	r := NewRouter()

	req := httptest.NewRequest(http.MethodGet, "/health", nil)
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("/health: %d", w.Code)
	}

	req = httptest.NewRequest(http.MethodGet, "/ready", nil)
	w = httptest.NewRecorder()
	r.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("/ready: %d", w.Code)
	}

	req = httptest.NewRequest(http.MethodGet, "/me", nil)
	w = httptest.NewRecorder()
	r.ServeHTTP(w, req)
	if w.Code != http.StatusUnauthorized {
		t.Fatalf("/me sin token: %d", w.Code)
	}

	tok := tk.Mint(keys.Issuer, time.Now().Add(time.Hour), true,
		[]string{permisos.RoleRecepcion}, keys.Kid, "clinica-norte")
	code, w := testsupport.DoGet(t, r, "/permisos", tok)
	if code != http.StatusOK {
		t.Fatalf("/permisos: %d body=%s", code, w.Body.String())
	}
	var body struct {
		Roles       []string `json:"roles"`
		Operaciones []string `json:"operaciones"`
		UsuarioID   string   `json:"usuarioId"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	if body.UsuarioID != "uuid-test" {
		t.Fatalf("usuarioId=%q want uuid-test", body.UsuarioID)
	}
	foundReserve, foundAlta := false, false
	for _, o := range body.Operaciones {
		if o == string(permisos.OpReservarReprogramarCancelar) {
			foundReserve = true
		}
		if o == string(permisos.OpAltaClinica) {
			foundAlta = true
		}
	}
	if !foundReserve {
		t.Fatalf("permisos recepción sin Reservar…: %v", body.Operaciones)
	}
	if foundAlta {
		t.Fatalf("permisos recepción no debe incluir AltaClinica: %v", body.Operaciones)
	}

	// JWT válido sin fila Usuario → 403
	identidad.SetUserStore(&testsupport.FakeUserStore{BySub: map[string]identidad.DomainUser{}})
	code, w = testsupport.DoGet(t, r, "/me", tok)
	if code != http.StatusForbidden {
		t.Fatalf("/me sin usuario BD: %d body=%s", code, w.Body.String())
	}
}

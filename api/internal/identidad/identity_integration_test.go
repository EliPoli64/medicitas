//go:build integration

package identidad

// Prueba de integración contra Compose real (Keycloak + API + Postgres).
//
// El token debe pedirse al mismo host que KC_ISSUER_URL (localhost). Si se pide
// a http://keycloak:6767 el iss del JWT no coincide y /me responde 401.
//
//	docker compose up -d --build
//	go test -tags=integration -count=1 -run TestIntegrationIdentity ./...
//
// Desde un contenedor (Docker Desktop):
//
//	API_BASE=http://host.docker.internal:8080
//	KC_TOKEN_URL=http://host.docker.internal:6767/realms/medicitas/protocol/openid-connect/token
//
// Variables opcionales: API_BASE, KC_TOKEN_URL, SMOKE_USER, SMOKE_PASS.

import (
	"net/http"
	"testing"
	"time"
	"medicitas/api/internal/testsupport/env"
	apitest "medicitas/api/internal/testsupport/api"
)

func TestIntegrationIdentityStack(t *testing.T) {
	apiBase := env.Or("API_BASE", "http://localhost:8080")
	tokenURL := env.Or("KC_TOKEN_URL", "http://localhost:6767/realms/medicitas/protocol/openid-connect/token")
	user := env.Or("SMOKE_USER", "recep-norte")
	pass := env.Or("SMOKE_PASS", "recep123")

	client := &http.Client{Timeout: 10 * time.Second}

	apitest.WaitReady(t, client, apiBase+"/ready")

	tok := apitest.FetchToken(t, client, tokenURL, user, pass)

	// /me
	me := apitest.GetJSON(t, client, apiBase+"/me", tok)
	if me["username"] != user {
		t.Fatalf("/me username=%v want %s", me["username"], user)
	}
	if me["usuarioId"] == nil || me["usuarioId"] == "" {
		t.Fatalf("/me sin usuarioId de BD: %v", me)
	}
	if me["clinicaIdentificador"] != "clinica-norte" {
		t.Fatalf("/me clinicaIdentificador=%v", me["clinicaIdentificador"])
	}

	// /pacientes + I5
	pac := apitest.GetJSON(t, client, apiBase+"/pacientes?clinicaId=clinica-sur", tok)
	if pac["clinicaIdentificador"] != "clinica-norte" {
		t.Fatalf("I5: clinica=%v", pac["clinicaIdentificador"])
	}
	lista, ok := pac["pacientes"].([]any)
	if !ok || len(lista) == 0 {
		t.Fatalf("esperaba pacientes norte: %v", pac)
	}

	// plat-admin no lee pacientes
	platTok := apitest.FetchToken(t, client, tokenURL, "plat-admin", "plat123")
	code, _ := apitest.GetRaw(t, client, apiBase+"/pacientes", platTok)
	if code != http.StatusForbidden {
		t.Fatalf("plat /pacientes=%d want 403", code)
	}

	// sin token
	code, _ = apitest.GetRaw(t, client, apiBase+"/me", "")
	if code != http.StatusUnauthorized {
		t.Fatalf("/me sin token=%d want 401", code)
	}
}



package keycloak

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"testing"
)

// RF1/RF2: la API habla con Keycloak como client confidencial del realm
// medicitas (client_credentials), no como admin del realm master.
func TestClientCredentialsTokenYAltaUsuario(t *testing.T) {
	var mu sync.Mutex
	tokenHits := 0
	var sawUser, sawRole, sawAssign bool

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		switch {
		case r.URL.Path == "/realms/medicitas/protocol/openid-connect/token":
			mu.Lock()
			tokenHits++
			mu.Unlock()
			vals, err := url.ParseQuery(string(body))
			if err != nil {
				t.Errorf("form token: %v", err)
			}
			if vals.Get("grant_type") != "client_credentials" ||
				vals.Get("client_id") != "api-admin" ||
				vals.Get("client_secret") != "medicitas-api-admin-dev" {
				t.Errorf("token form = %s", body)
			}
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(`{"access_token":"sa-token","expires_in":120}`))
		case strings.Contains(r.URL.Path, "/realms/master/"):
			t.Errorf("no debe pedir token de master: %s", r.URL.Path)
			http.Error(w, "master", http.StatusForbidden)
		case r.Method == http.MethodPost && r.URL.Path == "/admin/realms/medicitas/users":
			if r.Header.Get("Authorization") != "Bearer sa-token" {
				t.Errorf("authorization = %q", r.Header.Get("Authorization"))
			}
			sawUser = true
			w.WriteHeader(http.StatusCreated)
		case r.Method == http.MethodGet && r.URL.Path == "/admin/realms/medicitas/users":
			if r.URL.Query().Get("username") != "ana" {
				t.Errorf("username = %q", r.URL.Query().Get("username"))
			}
			_ = json.NewEncoder(w).Encode([]map[string]string{{"id": "sub-1", "username": "ana"}})
		case r.Method == http.MethodGet && r.URL.Path == "/admin/realms/medicitas/roles/adm-clinica":
			sawRole = true
			_ = json.NewEncoder(w).Encode(map[string]string{"id": "role-1", "name": "adm-clinica"})
		case r.Method == http.MethodPost && r.URL.Path == "/admin/realms/medicitas/users/sub-1/role-mappings/realm":
			sawAssign = true
			w.WriteHeader(http.StatusNoContent)
		default:
			t.Errorf("petición inesperada %s %s", r.Method, r.URL.RequestURI())
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()

	admin := &httpIdentityAdmin{
		baseURL:      srv.URL,
		realm:        "medicitas",
		clientID:     "api-admin",
		clientSecret: "medicitas-api-admin-dev",
		client:       srv.Client(),
	}
	ctx := context.Background()
	sub, err := admin.CreateUser(ctx, NewIDPUser{
		Username:             "ana",
		Password:             "secreta",
		Email:                "ana@example.com",
		ClinicaIdentificador: "clinica-norte",
		RealmRole:            "adm-clinica",
	})
	if err != nil {
		t.Fatalf("CreateUser: %v", err)
	}
	if sub != "sub-1" {
		t.Fatalf("sub = %q", sub)
	}
	if !sawUser || !sawRole || !sawAssign {
		t.Fatalf("user=%v role=%v assign=%v", sawUser, sawRole, sawAssign)
	}

	// Segunda llamada reutiliza el token cacheado.
	if _, err := admin.adminToken(ctx); err != nil {
		t.Fatalf("adminToken cacheado: %v", err)
	}
	mu.Lock()
	hits := tokenHits
	mu.Unlock()
	if hits != 1 {
		t.Fatalf("peticiones de token = %d, want 1 (caché)", hits)
	}
}

func TestAdminTokenPasswordSoloSinSecreto(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		if r.URL.Path != "/realms/master/protocol/openid-connect/token" {
			t.Errorf("path = %s", r.URL.Path)
			http.NotFound(w, r)
			return
		}
		vals, _ := url.ParseQuery(string(body))
		if vals.Get("grant_type") != "password" || vals.Get("client_id") != "admin-cli" ||
			vals.Get("username") != "admin" || vals.Get("password") != "cambiar" {
			t.Errorf("form = %s", body)
		}
		_, _ = w.Write([]byte(`{"access_token":"master-token","expires_in":120}`))
	}))
	defer srv.Close()

	admin := &httpIdentityAdmin{
		baseURL:  srv.URL,
		realm:    "medicitas",
		username: "admin",
		password: "cambiar",
		client:   srv.Client(),
	}
	tok, err := admin.adminToken(context.Background())
	if err != nil {
		t.Fatalf("adminToken: %v", err)
	}
	if tok != "master-token" {
		t.Fatalf("token = %q", tok)
	}
}

func TestNewFromEnvPrefiereClientSecret(t *testing.T) {
	t.Setenv("KC_ADMIN_URL", "http://keycloak:6767")
	t.Setenv("KC_REALM", "medicitas")
	t.Setenv("KC_ADMIN_CLIENT_ID", "")
	t.Setenv("KC_ADMIN_CLIENT_SECRET", "secreto")
	t.Setenv("KC_BOOTSTRAP_ADMIN_USERNAME", "admin")
	t.Setenv("KC_BOOTSTRAP_ADMIN_PASSWORD", "no-debe-usarse")

	admin := NewFromEnv().(*httpIdentityAdmin)
	if admin.clientID != "api-admin" || admin.clientSecret != "secreto" {
		t.Fatalf("client = %q / secret set=%v", admin.clientID, admin.clientSecret != "")
	}
}

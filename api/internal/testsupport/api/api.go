// Package api reúne los helpers HTTP de las pruebas de integración contra la
// API en ejecución (la pila de docker compose): espera de /ready, obtención
// de tokens en Keycloak y peticiones crudas.
//
// No importa ningún módulo de dominio.
package api

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/url"
	"strings"
	"testing"
	"time"
)

// WaitReady espera a que /ready responda 200.
func WaitReady(t *testing.T, client *http.Client, readyURL string) {
	t.Helper()
	deadline := time.Now().Add(90 * time.Second)
	for time.Now().Before(deadline) {
		resp, err := client.Get(readyURL)
		if err == nil {
			resp.Body.Close()
			if resp.StatusCode == http.StatusOK {
				return
			}
		}
		time.Sleep(2 * time.Second)
	}
	t.Fatalf("API no ready: %s", readyURL)
}

// FetchToken pide un token de usuario a Keycloak (grant_type=password).
func FetchToken(t *testing.T, client *http.Client, tokenURL, user, pass string) string {
	t.Helper()
	form := url.Values{}
	form.Set("client_id", "api")
	form.Set("username", user)
	form.Set("password", pass)
	form.Set("grant_type", "password")
	resp, err := client.Post(tokenURL, "application/x-www-form-urlencoded", strings.NewReader(form.Encode()))
	if err != nil {
		t.Fatalf("pedir token: %v", err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("token %s: %d %s", user, resp.StatusCode, body)
	}
	return extractAccessToken(string(body))
}

// extractAccessToken saca el access_token de la respuesta de Keycloak sin
// depender de la forma exacta del JSON.
func extractAccessToken(body string) string {
	const marker = `"access_token":"`
	i := strings.Index(body, marker)
	if i < 0 {
		return ""
	}
	rest := body[i+len(marker):]
	j := strings.Index(rest, `"`)
	if j < 0 {
		return ""
	}
	return rest[:j]
}

// GetRaw ejecuta un GET y devuelve el código y el cuerpo.
func GetRaw(t *testing.T, client *http.Client, rawURL, token string) (int, string) {
	t.Helper()
	req, err := http.NewRequest(http.MethodGet, rawURL, nil)
	if err != nil {
		t.Fatalf("construir GET %s: %v", rawURL, err)
	}
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	resp, err := client.Do(req)
	if err != nil {
		t.Fatalf("GET %s: %v", rawURL, err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	return resp.StatusCode, string(body)
}

// DoJSONRaw ejecuta una petición con cuerpo JSON y devuelve el código y el
// cuerpo.
func DoJSONRaw(t *testing.T, client *http.Client, method, rawURL, token, body string) (int, string) {
	t.Helper()
	req, err := http.NewRequest(method, rawURL, bytes.NewReader([]byte(body)))
	if err != nil {
		t.Fatalf("construir %s %s: %v", method, rawURL, err)
	}
	req.Header.Set("Content-Type", "application/json")
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	resp, err := client.Do(req)
	if err != nil {
		t.Fatalf("%s %s: %v", method, rawURL, err)
	}
	defer resp.Body.Close()
	out, _ := io.ReadAll(resp.Body)
	return resp.StatusCode, string(out)
}

// PostJSON ejecuta un POST con cuerpo JSON.
func PostJSON(t *testing.T, client *http.Client, rawURL, token, body string) (int, string) {
	t.Helper()
	return DoJSONRaw(t, client, http.MethodPost, rawURL, token, body)
}

// GetJSON ejecuta un GET y devuelve el código y el JSON ya decodificado.
func GetJSON(t *testing.T, client *http.Client, rawURL, token string) map[string]any {
	t.Helper()
	code, body := GetRaw(t, client, rawURL, token)
	if code != http.StatusOK {
		t.Fatalf("GET %s status=%d body=%s", rawURL, code, body)
	}
	var out map[string]any
	if err := json.Unmarshal([]byte(body), &out); err != nil {
		t.Fatal(err)
	}
	return out
}

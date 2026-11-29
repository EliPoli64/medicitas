// Package keys reúne las utilidades criptográficas y HTTP de las pruebas:
// un par RSA de un solo uso, su servidor JWKS, la emisión de tokens y los
// helpers de petición.
//
// No importa ningún módulo del proyecto: lo pueden usar las pruebas de
// cualquier paquete, incluidos los que testsupport no puede importar (para
// evitar ciclos).
package keys

import (
	"crypto/rand"
	"crypto/rsa"
	"encoding/base64"
	"fmt"
	"math/big"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
)

const (
	// Kid es el identificador de la llave RSA de prueba.
	Kid = "test-key"
	// Issuer es el issuer (iss) de los tokens de prueba.
	Issuer = "http://test/realms/medicitas"
)

// Keys es un par RSA de un solo uso con su servidor JWKS.
type Keys struct {
	priv *rsa.PrivateKey
}

// NewKeys genera un par RSA de prueba.
func NewKeys(t *testing.T) *Keys {
	t.Helper()
	priv, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	return &Keys{priv: priv}
}

// JWKSServer levanta el servidor que sirve las llaves públicas.
func (k *Keys) JWKSServer(t *testing.T) *httptest.Server {
	t.Helper()
	n := base64.RawURLEncoding.EncodeToString(k.priv.N.Bytes())
	e := base64.RawURLEncoding.EncodeToString(big.NewInt(int64(k.priv.E)).Bytes())
	body := fmt.Sprintf(`{"keys":[{"kty":"RSA","kid":%q,"n":%q,"e":%q}]}`, Kid, n, e)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, body)
	}))
	t.Cleanup(srv.Close)
	return srv
}

// Mint emite un token RS256 con los roles y la clínica indicados.
func (k *Keys) Mint(issuer string, exp time.Time, withExp bool, roles []string, kid, clinicaID string) string {
	return k.MintWithSub(issuer, exp, withExp, roles, kid, clinicaID, "test-user")
}

// MintWithSub emite un token RS256 con un "sub" concreto.
func (k *Keys) MintWithSub(issuer string, exp time.Time, withExp bool, roles []string, kid, clinicaID, sub string) string {
	claims := jwt.MapClaims{"iss": issuer, "sub": sub, "preferred_username": "tester", "azp": "api"}
	if withExp {
		claims["exp"] = exp.Unix()
	}
	if roles != nil {
		rs := make([]any, len(roles))
		for i, r := range roles {
			rs[i] = r
		}
		claims["realm_access"] = map[string]any{"roles": rs}
	}
	if clinicaID != "" {
		claims["clinica_id"] = clinicaID
	}
	tok := jwt.NewWithClaims(jwt.SigningMethodRS256, claims)
	tok.Header["kid"] = kid
	s, err := tok.SignedString(k.priv)
	if err != nil {
		panic(err)
	}
	return s
}

// DoGet ejecuta una petición GET con token opcional.
func DoGet(t *testing.T, r http.Handler, path, token string) (int, *httptest.ResponseRecorder) {
	t.Helper()
	req := httptest.NewRequest(http.MethodGet, path, nil)
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	return w.Code, w
}

// DoJSON ejecuta una petición con cuerpo JSON y token opcional.
func DoJSON(t *testing.T, r http.Handler, method, path, token, body string) (int, *httptest.ResponseRecorder) {
	t.Helper()
	req := httptest.NewRequest(method, path, strings.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	return w.Code, w
}

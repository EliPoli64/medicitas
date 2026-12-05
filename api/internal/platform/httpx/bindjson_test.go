package httpx

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
)

func TestBindJSONDetalleSeguro(t *testing.T) {
	gin.SetMode(gin.TestMode)

	type cuerpo struct {
		N int `json:"n"`
	}

	casos := []struct {
		nombre string
		body   string
		limite int64
		want   string
	}{
		{nombre: "tipo", body: `{"n":"texto"}`, want: `el campo "n" no tiene el tipo esperado`},
		{nombre: "vacio", body: ``, want: "cuerpo JSON vacío"},
		{nombre: "sintaxis", body: `{`, want: "sintaxis JSON inválida"},
		{nombre: "tamano", body: `{"n":1}`, limite: 4, want: "cuerpo supera el tamaño máximo permitido"},
	}

	for _, tc := range casos {
		t.Run(tc.nombre, func(t *testing.T) {
			r := gin.New()
			if tc.limite > 0 {
				r.Use(LimitarCuerpo(tc.limite))
			}
			r.POST("/x", func(c *gin.Context) {
				var req cuerpo
				if !BindJSON(c, &req) {
					return
				}
				c.Status(http.StatusNoContent)
			})

			req := httptest.NewRequest(http.MethodPost, "/x", strings.NewReader(tc.body))
			req.Header.Set("Content-Type", "application/json")
			w := httptest.NewRecorder()
			r.ServeHTTP(w, req)

			if w.Code != http.StatusBadRequest {
				t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
			}
			var body struct {
				Detalles []string `json:"detalles"`
			}
			if err := json.Unmarshal(w.Body.Bytes(), &body); err != nil {
				t.Fatalf("json: %v body=%s", err, w.Body.String())
			}
			if len(body.Detalles) != 1 || body.Detalles[0] != tc.want {
				t.Fatalf("detalles=%v, want %q", body.Detalles, tc.want)
			}
		})
	}
}

func TestBindJSONOK(t *testing.T) {
	gin.SetMode(gin.TestMode)
	r := gin.New()
	r.POST("/x", func(c *gin.Context) {
		var req struct {
			N int `json:"n"`
		}
		if !BindJSON(c, &req) {
			return
		}
		if req.N != 3 {
			c.Status(http.StatusUnprocessableEntity)
			return
		}
		c.Status(http.StatusNoContent)
	})
	req := httptest.NewRequest(http.MethodPost, "/x", strings.NewReader(`{"n":3}`))
	req.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	if w.Code != http.StatusNoContent {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
}

package httpx

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
)

func TestLimitarCuerpo(t *testing.T) {
	const max = int64(128)
	gin.SetMode(gin.TestMode)
	r := gin.New()
	r.Use(LimitarCuerpo(max))
	r.POST("/test", func(c *gin.Context) {
		var v struct {
			Data string `json:"data"`
		}
		if err := c.ShouldBindJSON(&v); err != nil {
			c.JSON(http.StatusBadRequest, gin.H{"error": "cuerpo inválido"})
			return
		}
		c.Status(http.StatusOK)
	})

	req := httptest.NewRequest(http.MethodPost, "/test", strings.NewReader(`{"data":"ok"}`))
	req.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("cuerpo pequeño: status %d, body %s", w.Code, w.Body.String())
	}

	grande := `{"data":"` + strings.Repeat("x", 256) + `"}`
	req = httptest.NewRequest(http.MethodPost, "/test", strings.NewReader(grande))
	req.Header.Set("Content-Type", "application/json")
	w = httptest.NewRecorder()
	r.ServeHTTP(w, req)
	if w.Code != http.StatusBadRequest {
		t.Fatalf("cuerpo grande: esperaba 400, obtuvo %d, body %s", w.Code, w.Body.String())
	}
}

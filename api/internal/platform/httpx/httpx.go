// Package httpx agrupa las utilidades HTTP compartidas por todos los módulos
// de dominio: hoy, el identificador de petición que correlaciona la bitácora
// (RF18).
package httpx

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/gin-gonic/gin"
)

// FechaRe valida fechas de calendario (YYYY-MM-DD) en los query params.
var FechaRe = regexp.MustCompile(`^\d{4}-\d{2}-\d{2}$`)

// ParseRFC3339Flexible parsea un timestamp RFC3339, con o sin fracción de
// segundo. Lo usan las rutas que reciben instantes del cliente.
func ParseRFC3339Flexible(s string) (time.Time, error) {
	s = strings.TrimSpace(s)
	if t, err := time.Parse(time.RFC3339, s); err == nil {
		return t, nil
	}
	return time.Parse(time.RFC3339Nano, s)
}

const ctxRequestIDKey = "requestID"

// RequestID genera un uuid v4 por petición y lo deja en el contexto.
// El identificador viaja a la bitácora para poder correlacionar la lectura o
// la escritura con la petición que la causó.
func RequestID() gin.HandlerFunc {
	return func(c *gin.Context) {
		c.Set(ctxRequestIDKey, NewRequestID())
		c.Next()
	}
}

// LimitarCuerpo envuelve el cuerpo de la petición con un tope de n bytes.
func LimitarCuerpo(n int64) gin.HandlerFunc {
	return func(c *gin.Context) {
		if c.Request.Body != nil {
			c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, n)
		}
		c.Next()
	}
}

// NewRequestID devuelve un uuid v4 aleatorio.
func NewRequestID() string {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		return ""
	}
	b[6] = (b[6] & 0x0f) | 0x40 // versión 4
	b[8] = (b[8] & 0x3f) | 0x80 // variante RFC 4122
	h := hex.EncodeToString(b[:])
	return fmt.Sprintf("%s-%s-%s-%s-%s", h[0:8], h[8:12], h[12:16], h[16:20], h[20:32])
}

// RequestIDFromContext devuelve el identificador de la petición ("" si no hay).
func RequestIDFromContext(c *gin.Context) string {
	v, ok := c.Get(ctxRequestIDKey)
	if !ok {
		return ""
	}
	id, _ := v.(string)
	return id
}

// BindJSON decodifica el cuerpo en dst. Si falla, responde 400 con un detalle
// en español que no incluye nombres internos de tipos Go, y devuelve false.
func BindJSON(c *gin.Context, dst any) bool {
	if err := c.ShouldBindJSON(dst); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{
			"error":    "cuerpo JSON inválido",
			"detalles": []string{detalleSeguroJSON(err)},
		})
		return false
	}
	return true
}

// detalleSeguroJSON traduce el error de decodificación a un texto estable.
func detalleSeguroJSON(err error) string {
	var typeErr *json.UnmarshalTypeError
	if errors.As(err, &typeErr) {
		if typeErr.Field != "" {
			return fmt.Sprintf("el campo %q no tiene el tipo esperado", typeErr.Field)
		}
		return "tipo de dato JSON inesperado"
	}
	if errors.Is(err, io.EOF) {
		return "cuerpo JSON vacío"
	}
	var maxErr *http.MaxBytesError
	if errors.As(err, &maxErr) {
		return "cuerpo supera el tamaño máximo permitido"
	}
	return "sintaxis JSON inválida"
}

// AbortRLS corta la petición cuando no se pudo fijar la sesión de la clínica
// (variables app.idp_sub / app.clinica_id / app.rol).
func AbortRLS(c *gin.Context) {
	c.AbortWithStatusJSON(http.StatusInternalServerError, gin.H{"error": "no se pudo fijar la sesión de la clínica"})
}

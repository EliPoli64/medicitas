// Package httpapi arma el router de la API.
//
// Cada módulo de dominio registra sus propias rutas (Register): el router no
// conoce el detalle de negocio, solo el orden de registro (las rutas con
// comodín y las estáticas del mismo prefijo no pueden cruzarse).
package httpapi

import (
	"context"
	"net/http"
	"time"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/agenda"
	"medicitas/api/internal/auditoria"
	"medicitas/api/internal/catalogo"
	"medicitas/api/internal/citas"
	"medicitas/api/internal/clinicas"
	"medicitas/api/internal/disponibilidad"
	"medicitas/api/internal/identidad"
	"medicitas/api/internal/notas"
	"medicitas/api/internal/operacion"
	"medicitas/api/internal/pacientes"
	"medicitas/api/internal/platform/httpx"
	"medicitas/api/internal/platform/postgres"
)

// NewRouter construye el router con las rutas de todos los módulos.
func NewRouter() *gin.Engine {
	r := gin.Default()

	// requestId por petición: correlaciona la bitácora (RF18).
	r.Use(httpx.RequestID())
	r.Use(httpx.LimitarCuerpo(1 << 20)) // 1 MiB

	r.GET("/health", func(c *gin.Context) {
		c.JSON(http.StatusOK, gin.H{"status": "OK"})
	})

	// Listo si Keycloak está configurado y Postgres responde a Ping.
	r.GET("/ready", func(c *gin.Context) {
		if !identidad.AuthConfigured() {
			c.JSON(http.StatusServiceUnavailable, gin.H{
				"status": "DOWN",
				"error":  "falta KC_ISSUER_URL o KC_JWKS_URL",
			})
			return
		}
		ctx, cancel := context.WithTimeout(c.Request.Context(), 2*time.Second)
		defer cancel()
		if err := postgres.Ping(ctx); err != nil {
			c.JSON(http.StatusServiceUnavailable, gin.H{
				"status": "DOWN",
				"error":  "postgres no disponible",
			})
			return
		}
		c.JSON(http.StatusOK, gin.H{"status": "OK"})
	})

	// Documentación: la especificación siempre; la UI solo en desarrollo.
	registerSwagger(r)

	// Módulos de dominio. El orden importa: las rutas con comodín (":id") y
	// las estáticas del mismo prefijo no pueden cruzarse.
	identidad.Register(r)
	clinicas.Register(r)
	catalogo.Register(r)
	agenda.Register(r)
	disponibilidad.Register(r)
	citas.Register(r)
	notas.Register(r)
	pacientes.Register(r)
	operacion.Register(r)
	auditoria.Register(r)

	return r
}

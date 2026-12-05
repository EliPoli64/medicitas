package notas

// Rutas del módulo de notas clínicas (RF15).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de notas en el router.
func Register(r *gin.Engine) {
	// RF15: nota clínica (solo el profesional que atendió la cita).
	r.POST("/citas/:id/nota", append(identidad.Secure(permisos.OpNotaClinica), createNota)...)
	r.GET("/citas/:id/nota", append(identidad.Secure(permisos.OpNotaClinica), getNota)...)
}

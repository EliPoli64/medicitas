package disponibilidad

// Rutas del módulo de disponibilidad (RF7, RF8).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de disponibilidad en el router.
func Register(r *gin.Engine) {
	// RF7/RF8: disponibilidad (matriz: adm-clinica, recepcion, profesional).
	r.GET("/profesionales/:id/disponibilidad", append(identidad.Secure(permisos.OpConsultarDisponibilidad), listDisponibilidadProfesional)...)
	r.GET("/servicios/:id/disponibilidad", append(identidad.Secure(permisos.OpConsultarDisponibilidad), listDisponibilidadServicio)...)
}

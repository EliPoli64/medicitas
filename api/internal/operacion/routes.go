package operacion

// Rutas del módulo de operación diaria (RF20, RF21).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de operación diaria en el router.
func Register(r *gin.Engine) {
	// RF20: agenda del día (zona de la clínica).
	r.GET("/agenda", append(identidad.Secure(permisos.OpAgendaDia), getAgenda)...)
	// RF21: conteo de citas por estado.
	r.GET("/citas/resumen", append(identidad.Secure(permisos.OpConteoCitas), getCitasResumen)...)
}

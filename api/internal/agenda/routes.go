package agenda

// Rutas del módulo de agenda del profesional (RF5, RF6).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de agenda en el router.
func Register(r *gin.Engine) {
	// RF5: horarios semanales (adm-clinica o profesional propio).
	r.GET("/profesionales/:id/horarios", append(identidad.Secure(permisos.OpHorariosBloqueos), listHorarios)...)
	r.POST("/profesionales/:id/horarios", append(identidad.Secure(permisos.OpHorariosBloqueos), createHorario)...)
	r.PATCH("/horarios/:id", append(identidad.Secure(permisos.OpHorariosBloqueos), updateHorario)...)

	// RF6: bloqueos + conflictos de citas reservadas.
	r.GET("/profesionales/:id/bloqueos", append(identidad.Secure(permisos.OpHorariosBloqueos), listBloqueos)...)
	r.POST("/profesionales/:id/bloqueos", append(identidad.Secure(permisos.OpHorariosBloqueos), createBloqueo)...)
	r.DELETE("/bloqueos/:id", append(identidad.Secure(permisos.OpHorariosBloqueos), deleteBloqueo)...)
}

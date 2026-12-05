package citas

// Rutas del módulo de ciclo de la cita (RF9–RF13).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de citas en el router.
func Register(r *gin.Engine) {
	// RF9–RF11: reservar / reprogramar / cancelar (adm-clinica, recepcion).
	r.POST("/citas", append(identidad.Secure(permisos.OpReservarReprogramarCancelar), createCita)...)
	r.POST("/citas/:id/reprogramar", append(identidad.Secure(permisos.OpReservarReprogramarCancelar), reprogramarCita)...)
	r.POST("/citas/:id/cancelar", append(identidad.Secure(permisos.OpReservarReprogramarCancelar), cancelarCita)...)
	// RF12: desenlace atendida|ausente (adm-clinica, recepcion, profesional propio).
	r.POST("/citas/:id/desenlace", append(identidad.Secure(permisos.OpRegistrarDesenlace), registrarDesenlace)...)
}

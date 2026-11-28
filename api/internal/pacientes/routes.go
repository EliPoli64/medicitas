package pacientes

// Rutas del módulo de pacientes (RF14, RF16).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de pacientes en el router.
func Register(r *gin.Engine) {
	// RF14 lectura + RF16 historial; escritura con OpPacientesEscritura.
	r.GET("/pacientes", append(identidad.Secure(permisos.OpPacientesLectura), listPacientes)...)
	r.POST("/pacientes", append(identidad.Secure(permisos.OpPacientesEscritura), createPaciente)...)
	r.GET("/pacientes/:id", append(identidad.Secure(permisos.OpPacientesLectura), getPaciente)...)
	r.PATCH("/pacientes/:id", append(identidad.Secure(permisos.OpPacientesEscritura), updatePaciente)...)
	r.POST("/pacientes/:id/contactos", append(identidad.Secure(permisos.OpPacientesEscritura), createContacto)...)
	r.GET("/pacientes/:id/citas", append(identidad.Secure(permisos.OpHistorialPaciente), listPacienteCitas)...)
	r.PATCH("/contactos/:id", append(identidad.Secure(permisos.OpPacientesEscritura), updateContacto)...)
}

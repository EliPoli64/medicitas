package clinicas

// Rutas del módulo de clínicas (RF1).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de clínicas en el router.
func Register(r *gin.Engine) {
	// RF1: alta de clínica + primer administrador (matriz: solo adm-plataforma).
	r.POST("/clinicas", append(identidad.Secure(permisos.OpAltaClinica), createClinica)...)
}

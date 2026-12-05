package auditoria

// Rutas del módulo de auditoría (RF19).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de la bitácora en el router.
func Register(r *gin.Engine) {
	// RF19: consulta de la bitácora (matriz: solo adm-clinica).
	r.GET("/bitacora", append(identidad.Secure(permisos.OpBitacora), listBitacora)...)
}

package catalogo

// Rutas del módulo de catálogo de la clínica (RF3, RF4).

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/permisos"
)

// Register registra las rutas de catálogo en el router.
func Register(r *gin.Engine) {
	// RF3: catálogo de servicios y especialidades (matriz: adm-clinica).
	r.GET("/especialidades", append(identidad.Secure(permisos.OpGestionCatalogo), listEspecialidades)...)
	r.GET("/servicios", append(identidad.Secure(permisos.OpGestionCatalogo), listServicios)...)
	r.POST("/servicios", append(identidad.Secure(permisos.OpGestionCatalogo), createServicio)...)
	r.PATCH("/servicios/:id", append(identidad.Secure(permisos.OpGestionCatalogo), updateServicio)...)

	// RF4: profesionales y servicios habilitados (matriz: adm-clinica).
	r.GET("/profesionales", append(identidad.Secure(permisos.OpGestionCatalogo), listProfesionales)...)
	r.POST("/profesionales", append(identidad.Secure(permisos.OpGestionCatalogo), createProfesional)...)
	r.PATCH("/profesionales/:id", append(identidad.Secure(permisos.OpGestionCatalogo), updateProfesional)...)
	r.PUT("/profesionales/:id/servicios", append(identidad.Secure(permisos.OpGestionCatalogo), setProfesionalServicios)...)
}

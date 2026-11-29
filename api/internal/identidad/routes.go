package identidad

// Rutas del módulo de identidad y usuarios (RF2, RF17).

import (
	"net/http"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/permisos"
)

// Register registra las rutas de identidad y de usuarios en el router.
func Register(r *gin.Engine) {
	// Identidad del token (RF17): quién soy y qué puedo hacer.
	r.GET("/me", AuthRequired(), LoadDomainUser(), me)
	r.GET("/permisos", AuthRequired(), LoadDomainUser(), listPermisos)

	// RF2: gestión de usuarios de la clínica (matriz: adm-clinica).
	r.GET("/usuarios", append(Secure(permisos.OpGestionCatalogo), listUsuarios)...)
	r.POST("/usuarios", append(Secure(permisos.OpGestionCatalogo), createUsuario)...)
	r.PATCH("/usuarios/:id", append(Secure(permisos.OpGestionCatalogo), updateUsuario)...)
}

// me describe la identidad efectiva: la del token y la fila de dominio.
func me(c *gin.Context) {
	id, ok := IdentityFromContext(c)
	if !ok {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "identidad no disponible"})
		return
	}
	du, ok := DomainUserFromContext(c)
	if !ok {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "usuario de dominio no disponible"})
		return
	}
	var clinicaJWT any
	if id.ClinicaID == "" {
		clinicaJWT = nil
	} else {
		clinicaJWT = id.ClinicaID
	}
	c.JSON(http.StatusOK, gin.H{
		"sub":                  id.Sub,
		"username":             id.Username,
		"roles":                id.Roles,
		"clinicaIdClaim":       clinicaJWT,
		"usuarioId":            du.UsuarioID,
		"idpSub":               du.IdpSub,
		"activo":               du.Activo,
		"clinicaIdentificador": du.ClinicaIdentificador,
		"rolCodigo":            du.RolCodigo,
	})
}

// listPermisos lista las capacidades según la matriz RF17; exige también Usuario
// en Postgres.
func listPermisos(c *gin.Context) {
	id, ok := IdentityFromContext(c)
	if !ok {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "identidad no disponible"})
		return
	}
	du, ok := DomainUserFromContext(c)
	if !ok {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "usuario de dominio no disponible"})
		return
	}
	rolRealm, ok := permisos.RolDesdeCodigoBD(du.RolCodigo)
	var ops []permisos.Operation
	if ok {
		ops = permisos.AllowedOperations([]string{rolRealm})
	}
	names := make([]string, len(ops))
	for i, op := range ops {
		names[i] = string(op)
	}
	c.JSON(http.StatusOK, gin.H{
		"roles":                id.Roles,
		"rolCodigo":            du.RolCodigo,
		"usuarioId":            du.UsuarioID,
		"clinicaIdentificador": du.ClinicaIdentificador,
		"operaciones":          names,
	})
}

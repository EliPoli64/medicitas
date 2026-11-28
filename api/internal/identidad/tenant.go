package identidad

// Tenant (I5) y utilidades compartidas del módulo.
//
// La clínica efectiva de una petición sale SIEMPRE de la fila "Usuario" en
// Postgres (vía JWT.sub = "Usuario"."idpSub"), nunca de un parámetro del
// cliente ni del claim del token. Por eso estas utilidades viven aquí y no en
// los dominios: la regla es la misma para todos.

import (
	"net/http"

	"github.com/gin-gonic/gin"
)

// ClinicaFromContext resuelve la clínica del dominio (I5) o responde error.
// storeUnavailable permite al dominio avisar que su almacén no está listo.
func ClinicaFromContext(c *gin.Context, storeUnavailable bool, unavailableMsg string) (string, bool) {
	if storeUnavailable {
		c.JSON(http.StatusServiceUnavailable, gin.H{"error": unavailableMsg})
		return "", false
	}
	du, ok := DomainUserFromContext(c)
	if !ok || du.ClinicaIdentificador == nil || *du.ClinicaIdentificador == "" {
		c.JSON(http.StatusForbidden, gin.H{"error": "usuario sin clínica"})
		return "", false
	}
	return *du.ClinicaIdentificador, true
}

// IdentityHasRole indica si la identidad validada del token tiene el rol dado.
func IdentityHasRole(id Identity, role string) bool {
	for _, r := range id.Roles {
		if r == role {
			return true
		}
	}
	return false
}

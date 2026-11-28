package httpapi

// Documentación interactiva de la API.
//
// La especificación (api/openapi/openapi.yaml) se sirve siempre en
// /openapi.yaml. La UI de Swagger se habilita solo en desarrollo: en
// producción la API no expone superficies de documentación (mismo criterio
// que el resto del sistema, donde lo sensible está protegido por la matriz
// RF17).

import (
	"net/http"
	"os"

	"github.com/gin-gonic/gin"

	"medicitas/api/openapi"
)

// swaggerEnabled indica si se debe servir la UI de Swagger.
func swaggerEnabled() bool {
	if os.Getenv("SWAGGER_ENABLED") == "1" || os.Getenv("SWAGGER_ENABLED") == "true" {
		return true
	}
	return os.Getenv("GIN_MODE") == "debug"
}

// registerSwagger expone la especificación y, si corresponde, la UI.
func registerSwagger(r *gin.Engine) {
	r.GET("/openapi.yaml", func(c *gin.Context) {
		c.Data(http.StatusOK, "application/yaml; charset=utf-8", openapi.Spec)
	})

	if !swaggerEnabled() {
		return
	}

	r.GET("/swagger", func(c *gin.Context) { c.String(http.StatusOK, swaggerHTML) })
	r.GET("/swagger/*any", func(c *gin.Context) { c.String(http.StatusOK, swaggerHTML) })
}

// swaggerHTML es la página mínima que monta Swagger UI sobre la
// especificación servida por la propia API.
const swaggerHTML = `<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>MediCitas API — Swagger UI</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css">
  <style>body{margin:0;background:#fafafa}</style>
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.onload = function () {
      window.ui = SwaggerUIBundle({
        url: '/openapi.yaml',
        dom_id: '#swagger-ui',
        deepLinking: true,
        presets: [SwaggerUIBundle.presets.apis],
        layout: 'BaseLayout',
        persistAuthorization: true
      });
    };
  </script>
</body>
</html>`

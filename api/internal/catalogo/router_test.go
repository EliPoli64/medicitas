package catalogo

// Router de pruebas del módulo: solo las rutas de catalogo, para que cada prueba
// ejercite su dominio sin depender del router completo de la API.

import (
	"github.com/gin-gonic/gin"

	"medicitas/api/internal/platform/httpx"
	"medicitas/api/internal/identidad"

)

// setupRouter arma el router del módulo.
func setupRouter() *gin.Engine {
	gin.SetMode(gin.TestMode)
	r := gin.New()
	r.Use(httpx.RequestID())
	Register(r)
	identidad.Register(r)
	return r
}

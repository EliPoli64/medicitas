// Package openapi expone la especificación de la API (OpenAPI 3.1) como
// recurso embebido en el binario: la UI de Swagger y cualquier cliente
// consumirán siempre la misma versión que está en el repositorio.
package openapi

import _ "embed"

// Spec es la especificación OpenAPI 3.1 de la API.
//
//go:embed openapi.yaml
var Spec []byte

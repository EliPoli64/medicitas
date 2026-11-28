package identidad

// Errores y patrones compartidos por los flujos de identidad (RF1 / RF2).
//
// RF1 (alta de clínica) crea el primer administrador de la clínica y RF2 crea
// usuarios de la clínica: los dos caminos chocan con las mismas restricciones
// de "Usuario", así que el error vive aquí y no duplicado por dominio.

import (
	"errors"
	"regexp"
)

var (
	// ErrUsuarioExists: el idpSub o el username ya están registrados.
	ErrUsuarioExists = errors.New("el usuario ya está registrado")

	// UsernameRe: lo mínimo para que el username sea usable como login de
	// Keycloak.
	UsernameRe = regexp.MustCompile(`^[a-zA-Z0-9._-]{3,64}$`)
)

package identidad

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGUserStore construye el store sobre PostgreSQL.
func NewPGUserStore(database *sql.DB) UserStore {
	return newPGUserStore(database)
}

// SetUserStore inyecta el store del módulo (arranque o tests).
func SetUserStore(s UserStore) { userStore = s }

// CurrentUserStore devuelve el store activo (nil si no hay).
func CurrentUserStore() UserStore { return userStore }

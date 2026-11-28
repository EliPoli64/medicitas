package identidad

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGUserAdminStore construye el store sobre PostgreSQL.
func NewPGUserAdminStore(database *sql.DB) UserAdminStore {
	return newPGUserAdminStore(database)
}

// SetUserAdminStore inyecta el store del módulo (arranque o tests).
func SetUserAdminStore(s UserAdminStore) { userAdminStore = s }

// CurrentUserAdminStore devuelve el store activo (nil si no hay).
func CurrentUserAdminStore() UserAdminStore { return userAdminStore }

package catalogo

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGServiceStore construye el store sobre PostgreSQL.
func NewPGServiceStore(database *sql.DB) ServiceStore {
	return newPGServiceStore(database)
}

// SetServiceStore inyecta el store del módulo (arranque o tests).
func SetServiceStore(s ServiceStore) { serviceStore = s }

// CurrentServiceStore devuelve el store activo (nil si no hay).
func CurrentServiceStore() ServiceStore { return serviceStore }

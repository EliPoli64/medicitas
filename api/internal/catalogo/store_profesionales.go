package catalogo

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGProfessionalStore construye el store sobre PostgreSQL.
func NewPGProfessionalStore(database *sql.DB) ProfessionalStore {
	return newPGProfessionalStore(database)
}

// SetProfessionalStore inyecta el store del módulo (arranque o tests).
func SetProfessionalStore(s ProfessionalStore) { professionalStore = s }

// CurrentProfessionalStore devuelve el store activo (nil si no hay).
func CurrentProfessionalStore() ProfessionalStore { return professionalStore }

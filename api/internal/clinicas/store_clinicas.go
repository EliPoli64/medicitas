package clinicas

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGClinicStore construye el store sobre PostgreSQL.
func NewPGClinicStore(database *sql.DB) ClinicStore {
	return newPGClinicStore(database)
}

// SetClinicStore inyecta el store del módulo (arranque o tests).
func SetClinicStore(s ClinicStore) { clinicStore = s }

// CurrentClinicStore devuelve el store activo (nil si no hay).
func CurrentClinicStore() ClinicStore { return clinicStore }

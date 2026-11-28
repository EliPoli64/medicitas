package pacientes

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGPatientStore construye el store sobre PostgreSQL.
func NewPGPatientStore(database *sql.DB) PatientStore {
	return newPGPatientStore(database)
}

// SetPatientStore inyecta el store del módulo (arranque o tests).
func SetPatientStore(s PatientStore) { patientStore = s }

// CurrentPatientStore devuelve el store activo (nil si no hay).
func CurrentPatientStore() PatientStore { return patientStore }

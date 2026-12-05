package citas

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGAppointmentStore construye el store sobre PostgreSQL.
func NewPGAppointmentStore(database *sql.DB) AppointmentStore {
	return newPGAppointmentStore(database)
}

// SetAppointmentStore inyecta el store del módulo (arranque o tests).
func SetAppointmentStore(s AppointmentStore) { appointmentStore = s }

// CurrentAppointmentStore devuelve el store activo (nil si no hay).
func CurrentAppointmentStore() AppointmentStore { return appointmentStore }

package agenda

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGScheduleStore construye el store sobre PostgreSQL.
func NewPGScheduleStore(database *sql.DB) ScheduleStore {
	return newPGScheduleStore(database)
}

// SetScheduleStore inyecta el store del módulo (arranque o tests).
func SetScheduleStore(s ScheduleStore) { scheduleStore = s }

// CurrentScheduleStore devuelve el store activo (nil si no hay).
func CurrentScheduleStore() ScheduleStore { return scheduleStore }

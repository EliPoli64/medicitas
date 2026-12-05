package operacion

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGAgendaStore construye el store sobre PostgreSQL.
func NewPGAgendaStore(database *sql.DB) AgendaStore {
	return newPGAgendaStore(database)
}

// SetAgendaStore inyecta el store del módulo (arranque o tests).
func SetAgendaStore(s AgendaStore) { agendaStore = s }

// CurrentAgendaStore devuelve el store activo (nil si no hay).
func CurrentAgendaStore() AgendaStore { return agendaStore }

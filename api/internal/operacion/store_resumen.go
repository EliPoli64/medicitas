package operacion

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGStatsStore construye el store sobre PostgreSQL.
func NewPGStatsStore(database *sql.DB) StatsStore {
	return newPGStatsStore(database)
}

// SetStatsStore inyecta el store del módulo (arranque o tests).
func SetStatsStore(s StatsStore) { statsStore = s }

// CurrentStatsStore devuelve el store activo (nil si no hay).
func CurrentStatsStore() StatsStore { return statsStore }

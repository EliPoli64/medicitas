package agenda

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGBlockStore construye el store sobre PostgreSQL.
func NewPGBlockStore(database *sql.DB) BlockStore {
	return newPGBlockStore(database)
}

// SetBlockStore inyecta el store del módulo (arranque o tests).
func SetBlockStore(s BlockStore) { blockStore = s }

// CurrentBlockStore devuelve el store activo (nil si no hay).
func CurrentBlockStore() BlockStore { return blockStore }

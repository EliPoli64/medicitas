package notas

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import "database/sql"

// NewPGNotaStore construye el store sobre PostgreSQL.
func NewPGNotaStore(database *sql.DB) NotaStore {
	return newPGNotaStore(database)
}

// SetNotaStore inyecta el store del módulo (arranque o tests).
func SetNotaStore(s NotaStore) { notaStore = s }

// CurrentNotaStore devuelve el store activo (nil si no hay).
func CurrentNotaStore() NotaStore { return notaStore }

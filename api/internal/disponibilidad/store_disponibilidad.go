package disponibilidad

// Store del módulo: inyección desde el arranque y acceso desde los handlers.
//
// El store es la frontera de persistencia del módulo. Los handlers dependen
// de la interfaz (no de PostgreSQL) para poder probarse con dobles.

import (
	"context"
	"database/sql"

	"medicitas/api/internal/platform/availabilitycache"
)

// NewPGDisponibilidadStore construye el store sobre PostgreSQL.
func NewPGDisponibilidadStore(database *sql.DB) DisponibilidadStore {
	return newPGDisponibilidadStore(database)
}

// SetDisponibilidadStore inyecta el store del módulo (arranque o tests).
func SetDisponibilidadStore(s DisponibilidadStore) { disponibilidadStore = s }

// CurrentDisponibilidadStore devuelve el store activo (nil si no hay).
func CurrentDisponibilidadStore() DisponibilidadStore { return disponibilidadStore }

// Loader calcula la disponibilidad real cuando la caché no tiene el snapshot
// (MISS). Es el puente entre el cálculo de RF7 y la caché.
type Loader interface {
	Load(context.Context, availabilitycache.Request) (availabilitycache.Snapshot, error)
}

// NewLoader construye el loader sobre el store de disponibilidad.
func NewLoader(store DisponibilidadStore) Loader {
	return newDisponibilidadLoader(store)
}

// SetLoader inyecta el loader de disponibilidad (arranque o tests).
func SetLoader(l Loader) { loaderDisponibilidad = l }

package disponibilidad

// Caché de disponibilidad (RF7 / I8).
//
// La caché es una optimización: PostgreSQL sigue siendo la fuente de verdad.
// Si Redis no respondió al arrancar, la caché queda deshabilitada (nil) y los
// handlers calculan la disponibilidad directamente desde PostgreSQL.

import "medicitas/api/internal/platform/availabilitycache"

// cache es la caché activa (nil cuando Redis no está disponible).
var cache *availabilitycache.Cache

// SetCache inyecta la caché (arranque o tests). nil = caché deshabilitada.
func SetCache(c *availabilitycache.Cache) { cache = c }

// Cache devuelve la caché activa (nil si está deshabilitada).
func Cache() *availabilitycache.Cache { return cache }

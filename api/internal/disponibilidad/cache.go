package disponibilidad

// Caché de disponibilidad (RF7 / I8).
//
// La caché es una optimización: PostgreSQL sigue siendo la fuente de verdad.
// Si Redis no respondió al arrancar, la caché queda deshabilitada (nil) y los
// handlers calculan la disponibilidad directamente desde PostgreSQL.
//
// El estado vive en availabilitycache para que agenda, catálogo y citas
// invaliden sin importar este dominio.

import "medicitas/api/internal/platform/availabilitycache"

// SetCache inyecta la caché (arranque o tests). nil = caché deshabilitada.
// También actualiza availabilitycache.Active, que es la que usan los otros dominios.
func SetCache(c *availabilitycache.Cache) { availabilitycache.SetActive(c) }

// Cache devuelve la caché activa (nil si está deshabilitada).
func Cache() *availabilitycache.Cache { return availabilitycache.Active() }

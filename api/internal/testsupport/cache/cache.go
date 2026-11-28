// Package cache ofrece el arnés de pruebas de la caché de disponibilidad:
// store en memoria, instalación de la caché activa y aserciones sobre el
// epoch de cada agenda.
//
// Vive aparte de testsupport porque necesita el módulo de disponibilidad, y
// los tests de disponibilidad usan helpers equivalentes propios (evitar un
// ciclo de importación).
package cache

import (
	"testing"

	"medicitas/api/internal/disponibilidad"
	"medicitas/api/internal/platform/availabilitycache"
)

// Store es el store en memoria usado por las pruebas.
type Store = availabilitycache.MemoryStore

// NewInstall construye un store en memoria y deja la caché activa en el
// módulo de disponibilidad. Devuelve el store para poder observar las
// escrituras.
func NewInstall(t *testing.T) *Store {
	t.Helper()

	store := availabilitycache.NewMemoryStore()
	cache, err := availabilitycache.NewCache(
		store,
		availabilitycache.DefaultConfig(),
		availabilitycache.WithVersionResolver(availabilitycache.NopVersionResolver{}),
	)
	if err != nil {
		t.Fatalf("NewCache() error = %v", err)
	}
	prev := disponibilidad.Cache()
	disponibilidad.SetCache(cache)
	t.Cleanup(func() { disponibilidad.SetCache(prev) })
	return store
}

// EpochKey devuelve la clave de epoch de una agenda.
func EpochKey(clinica, profesionalID string) string {
	key, err := availabilitycache.EpochKey(clinica, profesionalID)
	if err != nil {
		panic(err)
	}
	return key
}

// SeedEpoch deja un epoch previo en la caché.
func SeedEpoch(store *Store, clinica, profesionalID, token string) {
	store.Seed(EpochKey(clinica, profesionalID), token)
}

// AssertEpochRotated comprueba que el epoch de la agenda cambió.
func AssertEpochRotated(t *testing.T, store *Store, clinica, profesionalID, before string) {
	t.Helper()

	after, ok := store.Read(EpochKey(clinica, profesionalID))
	if !ok {
		t.Fatalf("no existe la clave de epoch %s/%s", clinica, profesionalID)
	}
	if after == before {
		t.Fatalf("el epoch de %s/%s no cambió", clinica, profesionalID)
	}
	if len(after) != 32 {
		t.Fatalf("epoch de %s/%s = %q, want 32 caracteres hex", clinica, profesionalID, after)
	}
}

// AssertEpochUnchanged comprueba que el epoch de la agenda no cambió.
func AssertEpochUnchanged(t *testing.T, store *Store, clinica, profesionalID, want string) {
	t.Helper()

	got, ok := store.Read(EpochKey(clinica, profesionalID))
	if !ok {
		t.Fatalf("no existe la clave de epoch %s/%s", clinica, profesionalID)
	}
	if got != want {
		t.Fatalf("el epoch de %s/%s cambió a %q, want %q", clinica, profesionalID, got, want)
	}
}

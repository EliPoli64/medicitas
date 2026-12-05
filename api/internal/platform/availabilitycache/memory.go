package availabilitycache

// Store en memoria para pruebas y para entornos sin Redis.
//
// Vive en la plataforma (no en el módulo de dominio) para que cualquier
// módulo pueda usarla sin ciclos de importación: la caché no depende de los
// dominios, los dominios dependen de la caché.

import (
	"context"
	"sync"
	"time"
)

// MemoryStore implementa Store sobre un mapa en memoria. Además de la
// interfaz, expone evidencia para las aserciones de las pruebas:
// cuántas escrituras hubo, con qué clave y qué error se inyectó.
type MemoryStore struct {
	mu    sync.Mutex
	value map[string]string

	// SetErr inyecta un fallo en cada escritura (caché caída).
	SetErr error
	// RequireActiveContext hace que las operaciones fallen si el contexto
	// está cancelado (prueba de que la invalidación se desacopla).
	RequireActiveContext bool

	setCalls   int
	lastSetKey string
}

// NewMemoryStore construye un store en memoria vacío.
func NewMemoryStore() *MemoryStore {
	return &MemoryStore{value: make(map[string]string)}
}

// Get devuelve ErrMiss cuando la clave no existe.
func (s *MemoryStore) Get(ctx context.Context, key string) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()

	if s.RequireActiveContext {
		if err := ctx.Err(); err != nil {
			return "", err
		}
	}
	v, ok := s.value[key]
	if !ok {
		return "", ErrMiss
	}
	return v, nil
}

// Set guarda un valor (ignora el TTL: el store es de vida corta).
func (s *MemoryStore) Set(ctx context.Context, key, value string, _ time.Duration) error {
	s.mu.Lock()
	defer s.mu.Unlock()

	s.setCalls++
	s.lastSetKey = key
	if s.RequireActiveContext {
		if err := ctx.Err(); err != nil {
			return err
		}
	}
	if s.SetErr != nil {
		return s.SetErr
	}
	s.value[key] = value
	return nil
}

// SetNX guarda un valor solo si la clave no existe.
func (s *MemoryStore) SetNX(ctx context.Context, key, value string, _ time.Duration) (bool, error) {
	s.mu.Lock()
	defer s.mu.Unlock()

	if s.RequireActiveContext {
		if err := ctx.Err(); err != nil {
			return false, err
		}
	}
	if _, ok := s.value[key]; ok {
		return false, nil
	}
	s.value[key] = value
	return true, nil
}

// Seed deja un valor directamente en el mapa (para simular un estado previo).
func (s *MemoryStore) Seed(key, value string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.value[key] = value
}

// Read devuelve el valor guardado y si la clave existe.
func (s *MemoryStore) Read(key string) (string, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	v, ok := s.value[key]
	return v, ok
}

// SetCount devuelve cuántas escrituras se hicieron.
func (s *MemoryStore) SetCount() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.setCalls
}

// LastSetKey devuelve la última clave escrita.
func (s *MemoryStore) LastSetKey() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.lastSetKey
}

// NopVersionResolver es un AgendaVersionResolver que siempre devuelve 0.
// Sirve en las pruebas donde la versión autoritativa no importa.
type NopVersionResolver struct{}

// Resolve devuelve siempre la versión 0.
func (NopVersionResolver) Resolve(context.Context, string, string) (int64, error) { return 0, nil }

// EpochKey devuelve la clave de epoch con la configuración por defecto. La
// usan las pruebas para sembrar y leer el epoch de una agenda.
func EpochKey(clinicaID, profesionalID string) (string, error) {
	b, err := newKeyBuilder(DefaultConfig())
	if err != nil {
		return "", err
	}
	return b.epochKey(clinicaID, profesionalID)
}

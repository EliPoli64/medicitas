package disponibilidad

// Pruebas de la invalidación de disponibilidad posterior a RF5/RF6.
//
// Usan la Cache real con un Store en memoria. Así se ejercita la rotación de
// epoch, la construcción de la clave y el manejo de errores sin depender de
// Redis ni de PostgreSQL.

import (
	"context"
	"errors"
	"strings"
	"testing"

	"medicitas/api/internal/platform/availabilitycache"
)

// recordingCacheStore es el store en memoria de la plataforma: los tests de
// la invalidación observan las escrituras (epoch rotado, errores inyectados).
type recordingCacheStore = availabilitycache.MemoryStore

func newRecordingCacheStore() *recordingCacheStore {
	return availabilitycache.NewMemoryStore()
}

// testEpochKey replica el layout documentado de la clave de epoch.
func seedEpoch(store *recordingCacheStore, clinica, profesionalID, token string) {
	store.Seed(epochKeyFor(clinica, profesionalID), token)
}

// epochKeyFor es la variante sin *testing.T para los helpers de aserción.
func epochKeyFor(clinica, profesionalID string) string {
	key, err := availabilitycache.EpochKey(clinica, profesionalID)
	if err != nil {
		panic(err)
	}
	return key
}

func assertEpochRotated(t *testing.T, store *recordingCacheStore, clinica, profesionalID, before string) {
	t.Helper()

	after, ok := store.Read(epochKeyFor(clinica, profesionalID))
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

func assertEpochUnchanged(t *testing.T, store *recordingCacheStore, clinica, profesionalID, want string) {
	t.Helper()

	got, ok := store.Read(epochKeyFor(clinica, profesionalID))
	if !ok {
		t.Fatalf("no existe la clave de epoch %s/%s", clinica, profesionalID)
	}
	if got != want {
		t.Fatalf("el epoch de %s/%s cambió a %q, want %q", clinica, profesionalID, got, want)
	}
}

// installAvailabilityCache construye la caché sobre el store en memoria y la
// deja activa en el módulo (la invalidación la usa).
func installAvailabilityCache(t *testing.T, store availabilitycache.Store) *availabilitycache.Cache {
	t.Helper()

	cache, err := availabilitycache.NewCache(
		store,
		availabilitycache.DefaultConfig(),
		availabilitycache.WithVersionResolver(availabilitycache.NopVersionResolver{}),
	)
	if err != nil {
		t.Fatalf("NewCache() error = %v", err)
	}

	prev := cache
	SetCache(cache)
	t.Cleanup(func() { SetCache(prev) })
	return cache
}

func TestInvalidarDisponibilidadSinCacheEsNoOp(t *testing.T) {
	prev := Cache()
	SetCache(nil)
	t.Cleanup(func() { SetCache(prev) })

	if err := InvalidateAgenda(context.Background(), "clinica-norte", "p1"); err != nil {
		t.Fatalf("error = %v, want nil sin caché", err)
	}
}

func TestInvalidarDisponibilidadRotaSoloLaAgendaObjetivo(t *testing.T) {
	store := newRecordingCacheStore()
	installAvailabilityCache(t, store)

	const (
		clinicaNorte = "clinica-norte"
		clinicaSur   = "clinica-sur"
		profUno      = "p1"
		profDos      = "p2"
	)
	old := strings.Repeat("a", 32)
	seedEpoch(store, clinicaNorte, profUno, old)
	seedEpoch(store, clinicaNorte, profDos, old)
	seedEpoch(store, clinicaSur, profUno, old)

	if err := InvalidateAgenda(context.Background(), clinicaNorte, profUno); err != nil {
		t.Fatalf("InvalidateAgenda() error = %v", err)
	}

	assertEpochRotated(t, store, clinicaNorte, profUno, old)
	assertEpochUnchanged(t, store, clinicaNorte, profDos, old)
	assertEpochUnchanged(t, store, clinicaSur, profUno, old)

	if got := store.SetCount(); got != 1 {
		t.Fatalf("Set() calls = %d, want 1", got)
	}
	if got := store.LastSetKey(); got != epochKeyFor(clinicaNorte, profUno) {
		t.Fatalf("última clave invalidada = %q", got)
	}
}

func TestInvalidarDisponibilidadErrorEsExplicito(t *testing.T) {
	store := newRecordingCacheStore()
	installAvailabilityCache(t, store)

	old := strings.Repeat("b", 32)
	seedEpoch(store, "clinica-norte", "p1", old)
	store.SetErr = errors.New("redis caído")

	err := InvalidateAgenda(context.Background(), "clinica-norte", "p1")
	if !errors.Is(err, availabilitycache.ErrCacheInvalidation) {
		t.Fatalf("error = %v, want ErrCacheInvalidation", err)
	}
	if !strings.Contains(err.Error(), "redis caído") {
		t.Fatalf("error = %v, want it to preserve the cause", err)
	}
	// Un SET fallido no debe publicar un epoch nuevo.
	assertEpochUnchanged(t, store, "clinica-norte", "p1", old)
}

func TestInvalidarDisponibilidadIgnoraCancelacionDelCliente(t *testing.T) {
	store := newRecordingCacheStore()
	store.RequireActiveContext = true
	installAvailabilityCache(t, store)

	old := strings.Repeat("c", 32)
	seedEpoch(store, "clinica-norte", "p1", old)

	ctx, cancel := context.WithCancel(context.Background())
	cancel()

	if err := InvalidateAgenda(ctx, "clinica-norte", "p1"); err != nil {
		t.Fatalf("error = %v; la invalidación debe desacoplarse de la cancelación", err)
	}
	assertEpochRotated(t, store, "clinica-norte", "p1", old)
}

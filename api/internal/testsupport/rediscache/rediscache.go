// Package rediscache es el arnés de las pruebas de integración de la caché
// de disponibilidad contra un Redis real: levanta la caché con prefijo
// propio, siembra un snapshot, lee el epoch y comprueba la invalidación.
//
// No importa ningún módulo de dominio: lo usan las pruebas de integración de
// los módulos que mutan una agenda (agenda, catálogo).
package rediscache

import (
	"context"
	"fmt"
	"os"
	"strconv"
	"testing"
	"time"

	"github.com/redis/go-redis/v9"

	"medicitas/api/internal/disponibilidad"
	"medicitas/api/internal/platform/availabilitycache"
	"medicitas/api/internal/testsupport/fixtures"
)

// New levanta una caché real sobre Redis con un prefijo único. Devuelve la
// caché, el cliente y el prefijo. Las claves del prefijo se limpian al
// terminar la prueba (SCAN + DEL; nunca FLUSHDB).
func New(t *testing.T) (*availabilitycache.Cache, *redis.Client, string) {
	t.Helper()

	addr := os.Getenv("REDIS_ADDR")
	if addr == "" {
		addr = "localhost:6379"
	}
	password := os.Getenv("REDIS_PASSWORD")
	db := 15
	if raw := os.Getenv("REDIS_DB"); raw != "" {
		parsed, err := strconv.Atoi(raw)
		if err != nil {
			t.Fatalf("REDIS_DB = %q no es un número", raw)
		}
		db = parsed
	}

	client := redis.NewClient(&redis.Options{
		Addr:        addr,
		Password:    password,
		DB:          db,
		DialTimeout: 2 * time.Second,
	})
	pingCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if err := client.Ping(pingCtx).Err(); err != nil {
		_ = client.Close()
		t.Fatalf("Redis no disponible en %s: %v", addr, err)
	}

	prefix := fmt.Sprintf("medicitas-it-%s", fixtures.Sufijo())
	t.Cleanup(func() {
		cleanupPrefix(t, client, prefix)
		_ = client.Close()
	})

	store, err := availabilitycache.NewRedisStore(availabilitycache.RedisConfig{
		Addr:         addr,
		Password:     password,
		DB:           db,
		DialTimeout:  2 * time.Second,
		ReadTimeout:  time.Second,
		WriteTimeout: time.Second,
	})
	if err != nil {
		t.Fatalf("NewRedisStore() error = %v", err)
	}
	t.Cleanup(func() { _ = store.Close() })

	cfg := availabilitycache.DefaultConfig()
	cfg.Prefix = prefix
	cache, err := availabilitycache.NewCache(
		store,
		cfg,
		availabilitycache.WithVersionResolver(availabilitycache.NopVersionResolver{}),
	)
	if err != nil {
		t.Fatalf("NewCache() error = %v", err)
	}

	// La caché queda activa en el módulo de disponibilidad: los handlers que
	// mutan una agenda invalidan esta caché (y no otra).
	prev := disponibilidad.Cache()
	disponibilidad.SetCache(cache)
	t.Cleanup(func() { disponibilidad.SetCache(prev) })

	return cache, client, prefix
}

// cleanupPrefix borra las claves del prefijo de la prueba.
func cleanupPrefix(t *testing.T, client *redis.Client, prefix string) {
	t.Helper()

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	var cursor uint64
	for {
		keys, next, err := client.Scan(ctx, cursor, prefix+":*", 100).Result()
		if err != nil {
			t.Logf("cleanup: SCAN %q: %v", prefix, err)
			return
		}
		if len(keys) > 0 {
			if err := client.Del(ctx, keys...).Err(); err != nil {
				t.Logf("cleanup: DEL %v: %v", keys, err)
			}
		}
		cursor = next
		if cursor == 0 {
			return
		}
	}
}

// Loader devuelve un cargador sintético: un solo espacio el 20/11/2026 a las
// 14:00. Sirve para sembrar la caché sin tocar PostgreSQL.
func Loader() availabilitycache.LoaderFunc {
	return func(_ context.Context, req availabilitycache.Request) (availabilitycache.Snapshot, error) {
		return availabilitycache.Snapshot{
			SchemaVersion:   availabilitycache.SnapshotSchemaVersion,
			ClinicaID:       req.ClinicaID,
			ProfesionalID:   req.ProfesionalID,
			ServicioID:      req.ServicioID,
			Fecha:           req.Fecha,
			ZonaHoraria:     "America/Costa_Rica",
			DuracionMinutos: 30,
			PasoMinutos:     req.PasoMinutos,
			Espacios: []availabilitycache.Slot{{
				Inicio: time.Date(2026, 11, 20, 14, 0, 0, 0, time.UTC),
				Fin:    time.Date(2026, 11, 20, 14, 30, 0, 0, time.UTC),
			}},
			GeneradoEn: time.Now().UTC(),
		}, nil
	}
}

// EpochKey devuelve la clave de epoch de una agenda con el prefijo dado.
func EpochKey(prefix string, req availabilitycache.Request) string {
	return prefix + ":avail:" + availabilitycache.DefaultFormatVersion +
		":epoch:" + req.ClinicaID + ":" + req.ProfesionalID
}

// Seed llena la caché y devuelve el epoch vigente.
func Seed(t *testing.T, cache *availabilitycache.Cache, client *redis.Client, prefix string, req availabilitycache.Request) string {
	t.Helper()

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	load := Loader()
	if res, err := cache.GetOrLoad(ctx, req, load); err != nil || res.Hit {
		t.Fatalf("consulta inicial: hit=%v err=%v", res.Hit, err)
	}
	if res, err := cache.GetOrLoad(ctx, req, load); err != nil || !res.Hit {
		t.Fatalf("consulta repetida: hit=%v err=%v", res.Hit, err)
	}

	before, err := client.Get(ctx, EpochKey(prefix, req)).Result()
	if err != nil {
		t.Fatalf("leer epoch inicial: %v", err)
	}
	return before
}

// AssertInvalidated comprueba que el epoch cambió y que la entrada anterior
// dejó de servirse.
func AssertInvalidated(t *testing.T, cache *availabilitycache.Cache, client *redis.Client, prefix string, req availabilitycache.Request, before string) {
	t.Helper()

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	after, err := client.Get(ctx, EpochKey(prefix, req)).Result()
	if err != nil {
		t.Fatalf("leer epoch final: %v", err)
	}
	if after == before {
		t.Fatal("el epoch no cambió después de la mutación")
	}
	t.Logf("epoch %s: %s -> %s", EpochKey(prefix, req), before, after)

	res, err := cache.GetOrLoad(ctx, req, Loader())
	if err != nil {
		t.Fatalf("GetOrLoad() posterior error = %v", err)
	}
	if res.Hit {
		t.Fatal("se sirvió una entrada cacheada bajo el epoch anterior")
	}
}

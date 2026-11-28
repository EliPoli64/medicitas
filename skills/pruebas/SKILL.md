---
name: pruebas
description: Cómo correr y escribir las pruebas de MediCitas (unitarias, de integración y el smoke end-to-end), qué cubre cada suite y qué reglas siguen los fixtures.
---

# Pruebas

## Comandos

```bash
cd api

# Unitarias: sin Docker, stores falsos
go test ./...

# Integración: contra la pila real (docker compose up ya levantado)
go test -tags=integration ./...

# Sin Go en el host: el contenedor oficial
docker run --rm -v "$PWD/api:/src:z" -w /src golang:1.25-alpine go test ./...
docker run --rm --network host -v "$PWD/api:/src:z" -w /src golang:1.25-alpine go test -tags=integration ./...
```

Variables de entorno de las pruebas de integración (con valores por defecto):

| Variable | Por defecto |
|----------|-------------|
| `DB_HOST` / `DB_PORT` | `localhost` / `5432` |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | `medicitas` / `cambiar_en_local` / `medicitas` |
| `REDIS_ADDR` / `REDIS_PASSWORD` / `REDIS_DB` | `localhost:6379` / vacío / `15` |
| `API_BASE` | `http://localhost:8080` |
| `KC_TOKEN_URL` | `http://localhost:6767/realms/medicitas/protocol/openid-connect/token` |

End-to-end (requiere la pila arriba):

```bash
./scripts/e2e-smoke.sh            # 12 fases, resumen PASS/FAIL
./scripts/e2e-smoke.sh --up       # además levanta la pila y espera /ready
./scripts/e2e-smoke.sh --with-go  # añade unitarias e integración
```

## Qué cubre cada suite

| Suite | Dónde | Qué comprueba |
|-------|-------|---------------|
| Unitarias | `api/internal/**/*_test.go` | Handlers con stores falsos: matriz, validaciones, códigos HTTP |
| Integración | `api/internal/**/*_test.go` (`//go:build integration`) | Contra Postgres, Redis, Keycloak y la API real |
| Smoke e2e | `scripts/e2e-smoke.sh` | Flujo completo por fases, con verificación por SQL |

Trazabilidad requisito ↔ prueba: `docs/informe-pruebas.md`.

## Reglas de los fixtures

- Cada prueba crea sus **propias** fixtures con sufijo único: las suites son
  idempotentes y no ensucian la semilla.
- Los fixtures de PostgreSQL viven en `internal/testsupport/fixtures`
  (`AgendaVersion`, `HorarioYPaciente`, `CitaReservada`, `SegundoProfesional`).
- Las llaves RSA, el servidor JWKS y los helpers HTTP están en
  `internal/testsupport/keys` y `internal/testsupport/api`.
- Los dobles de los almacenes están en `internal/testsupport` (`FakeUserStore`,
  `FakeAuditStore`, `FakeIdentityAdmin`).
- La caché en memoria es `availabilitycache.NewMemoryStore()`; contra Redis
  real, `internal/testsupport/rediscache`.
- Cada prueba restaura lo que cambió (stores, caché, reloj): `nowFn` se
  congela con `t.Cleanup`.

## Antes de abrir el PR

```bash
cd api && go vet ./... && go test ./...
docker compose up -d --build api && go test -tags=integration ./...
./scripts/e2e-smoke.sh
```

Si una prueba falla por datos de una ejecución anterior, se limpia el volumen
(`docker compose down -v`) y se vuelve a sembrar: el seed es idempotente.

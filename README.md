# MediCitas — Etapa 1 (OLTP)

Plataforma SaaS multi-tenant de gestión de citas médicas. API REST sin
interfaz gráfica, PostgreSQL con Row Level Security, Keycloak para identidad
y Redis para la caché de disponibilidad.

Proyecto del curso de Arquitectura e Ingeniería de Datos (Bases de Datos 2).

**Integrantes:** Matías Benavides Sandoval · Cristian Borbon Martínez ·
Elías Ramírez Hernández

Enunciados: [Etapa 1](docs/enunciado-etapa1.md) · [Etapa 2](spec.md) · Puesta en marcha:
[`SETUP.md`](SETUP.md) · Instrucciones para agentes: [`AGENTS.md`](AGENTS.md)

## Servicios

| Servicio | Rol |
|----------|-----|
| `api` | Dominio HTTP (JWT, permisos RF17, rutas) |
| `db` | Fuente de verdad relacional (PostgreSQL) |
| `keycloak` | Identidad OIDC (realm `medicitas`) |
| `redis` | Caché de disponibilidad (RF7) |
| `seed` | Job one-shot de datos demo |

La API orquesta; la clínica de dominio se resuelve en PostgreSQL vía
`"Usuario"."idpSub"` = `sub` del token (invariante I5).

## Arranque rápido

```bash
cp .env.example .env
docker compose up --build
curl -s http://localhost:8080/health
```

Detalle de variables, tokens, pruebas y troubleshooting: [`SETUP.md`](SETUP.md).

## Estructura del repositorio

```text
.
├── api/                  # API Go
│   ├── cmd/server/       # arranque (cablea stores, caché y Keycloak)
│   ├── internal/         # módulos por dominio + plataforma + testsupport
│   └── openapi/          # especificación OpenAPI 3.1
├── db/migrations/        # Esquema, RLS, roles SQL y triggers
├── seed/                 # Job one-shot de datos demo y usuarios de Keycloak
├── id-provider/          # Keycloak + import/medicitas-realm.json
├── docs/                 # Documentación (índice abajo)
├── skills/               # Skills del proyecto (para agentes)
├── scripts/              # e2e-smoke.sh, smoke-identidad.ps1
├── docker-compose.yml    # api + db + keycloak + redis + seed
├── AGENTS.md             # Instrucciones operativas para agentes
├── SETUP.md              # Instalación paso a paso
└── spec.md               # Enunciado de la Etapa 2 (OLAP)
```

La API está organizada en **módulos por dominio** (`identidad`, `clinicas`,
`catalogo`, `agenda`, `disponibilidad`, `citas`, `pacientes`, `notas`,
`auditoria`, `operacion`), con la infraestructura compartida en
`internal/platform` (`postgres`, `httpx`, `keycloak`, `availabilitycache`,
`availabilityversion`, `audit`, `rlsctx`) y los módulos sin importaciones
cruzadas entre dominios (`httpapi/arquitectura_test.go`).

## Documentación

| Documento | Contenido |
|-----------|-----------|
| [`docs/diccionario-datos.md`](docs/diccionario-datos.md) | **Diccionario de datos**: tabla, columna, tipo y reglas |
| [`docs/api/`](docs/api/) | **Contratos de la API** por dominio |
| [`api/openapi/openapi.yaml`](api/openapi/openapi.yaml) | Especificación OpenAPI 3.1 (Swagger) |
| [`docs/http/`](docs/http/) | Colecciones de peticiones por requisito |
| [`docs/diagramas/`](docs/diagramas/) | Diagramas de secuencia de los flujos críticos |
| [`docs/arquitectura-etapa1.md`](docs/arquitectura-etapa1.md) | Mapa de la arquitectura y avance por RF |
| [`docs/modelo-datos.md`](docs/modelo-datos.md) | Entidades y normalización (3FN) |
| [`docs/esquema-er.md`](docs/esquema-er.md) | Diagrama ER |
| [`docs/multi-tenancy.md`](docs/multi-tenancy.md) · [`docs/rls.md`](docs/rls.md) | Aislamiento entre clínicas |
| [`docs/keycloak.md`](docs/keycloak.md) | Realm, roles, tokens, contrato del seed |
| [`docs/cache-disponibilidad.md`](docs/cache-disponibilidad.md) | Diseño de la caché de disponibilidad |
| [`docs/disponibilidad.md`](docs/disponibilidad.md) | Cálculo de RF7/RF8 e índices con `EXPLAIN` |
| [`docs/informe-pruebas.md`](docs/informe-pruebas.md) | Trazabilidad RF/I ↔ pruebas |
| [`docs/division-trabajo.md`](docs/division-trabajo.md) | Reparto de responsabilidades |
| [`docs/declaracion-ia.md`](docs/declaracion-ia.md) | Declaración de uso de inteligencia artificial |

## Pruebas

```bash
cd api
go test ./...                      # unitarias (sin Docker)
go test -tags=integration ./...    # integración (requiere la pila arriba)
./scripts/e2e-smoke.sh             # smoke end-to-end (12 fases)
```

La trazabilidad entre requisitos, invariantes y pruebas está en
[`docs/informe-pruebas.md`](docs/informe-pruebas.md).

## Pregunta rectora (defensa)

> Dos recepcionistas reservan el último espacio de la agenda exactamente al
> mismo tiempo. ¿Qué hace el sistema, por qué y cómo se demuestra?

El diagrama del flujo está en
[`docs/diagramas/rf9-reserva-cita.md`](docs/diagramas/rf9-reserva-cita.md).

# MediCitas — Etapa 1 (OLTP)

Plataforma SaaS multi-tenant de gestión de citas médicas. API REST sin
interfaz gráfica, PostgreSQL con Row Level Security, Keycloak para identidad
y Redis para la caché de disponibilidad.

Proyecto del curso de Arquitectura e Ingeniería de Datos (Bases de Datos 2).

**Integrantes:** Matías Benavides Sandoval · Cristian Borbon Martínez ·
Elías Ramírez Hernández

Enunciados: [Etapa 1](docs/etapa1/enunciado.md) · [Etapa 2](docs/etapa2/enunciado.md) · Puesta en marcha:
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
├── docs/                 # Documentación: etapa1/, etapa2/, harness/ (índice abajo)
├── etapa2/               # Etapa 2 (código OLAP: jobs, control, ddl, tests)
├── skills/               # Skills del proyecto (para agentes)
├── scripts/              # e2e-smoke.sh, smoke-identidad.ps1
├── docker-compose.yml    # api + db + keycloak + redis + seed
├── AGENTS.md             # Instrucciones operativas para agentes
└── SETUP.md              # Instalación paso a paso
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
| [`docs/etapa1/diccionario-datos.md`](docs/etapa1/diccionario-datos.md) | **Diccionario de datos**: tabla, columna, tipo y reglas |
| [`docs/etapa1/api/`](docs/etapa1/api/) | **Contratos de la API** por dominio |
| [`api/openapi/openapi.yaml`](api/openapi/openapi.yaml) | Especificación OpenAPI 3.1 (Swagger) |
| [`docs/etapa1/http/`](docs/etapa1/http/) | Colecciones de peticiones por requisito |
| [`docs/etapa1/diagramas/`](docs/etapa1/diagramas/) | Diagramas de secuencia de los flujos críticos |
| [`docs/etapa1/arquitectura.md`](docs/etapa1/arquitectura.md) | Mapa de la arquitectura y avance por RF |
| [`docs/etapa1/modelo-datos.md`](docs/etapa1/modelo-datos.md) | Entidades y normalización (3FN) |
| [`docs/etapa1/esquema-er.md`](docs/etapa1/esquema-er.md) | Diagrama ER |
| [`docs/etapa1/multi-tenancy.md`](docs/etapa1/multi-tenancy.md) · [`docs/etapa1/rls.md`](docs/etapa1/rls.md) | Aislamiento entre clínicas |
| [`docs/etapa1/keycloak.md`](docs/etapa1/keycloak.md) | Realm, roles, tokens, contrato del seed |
| [`docs/etapa1/cache-disponibilidad.md`](docs/etapa1/cache-disponibilidad.md) | Diseño de la caché de disponibilidad |
| [`docs/etapa1/disponibilidad.md`](docs/etapa1/disponibilidad.md) | Cálculo de RF7/RF8 e índices con `EXPLAIN` |
| [`docs/etapa1/informe-pruebas.md`](docs/etapa1/informe-pruebas.md) | Trazabilidad RF/I ↔ pruebas |
| [`docs/etapa1/division-trabajo.md`](docs/etapa1/division-trabajo.md) | Reparto de responsabilidades |
| [`docs/etapa2/guia.md`](docs/etapa2/guia.md) | **Etapa 2 (OLAP)**: guía operativa, comandos y CA1 |
| [`docs/etapa2/plan-trabajo.md`](docs/etapa2/plan-trabajo.md) | Reparto de la Etapa 2 (frentes EL/CR/MA) |
| [`docs/etapa2/enunciado.md`](docs/etapa2/enunciado.md) | Enunciado de la Etapa 2 |
| [`docs/harness/declaracion-ia.md`](docs/harness/declaracion-ia.md) | Declaración de uso de inteligencia artificial |

## Pruebas

```bash
cd api
go test ./...                      # unitarias (sin Docker)
go test -tags=integration ./...    # integración (requiere la pila arriba)
./scripts/e2e-smoke.sh             # smoke end-to-end (12 fases)
```

La trazabilidad entre requisitos, invariantes y pruebas está en
[`docs/etapa1/informe-pruebas.md`](docs/etapa1/informe-pruebas.md).

## Pregunta rectora (defensa)

> Dos recepcionistas reservan el último espacio de la agenda exactamente al
> mismo tiempo. ¿Qué hace el sistema, por qué y cómo se demuestra?

El diagrama del flujo está en
[`docs/etapa1/diagramas/rf9-reserva-cita.md`](docs/etapa1/diagramas/rf9-reserva-cita.md).

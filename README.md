# MediCitas — OLTP + OLAP

Plataforma SaaS multi-tenant de gestión de citas médicas. API REST sin
interfaz gráfica, PostgreSQL con Row Level Security, Keycloak para identidad
y Redis para la caché de disponibilidad (Etapa 1). Sobre ese OLTP, un pipeline
de extracción, Spark, Hive Metastore y Superset construye el warehouse analítico
(Etapa 2).

Proyecto del curso de Arquitectura e Ingeniería de Datos (Bases de Datos 2).

**Integrantes:** Matías Benavides Sandoval · Cristian Borbon Martínez ·
Elías Ramírez Hernández

Enunciados: [Etapa 1](docs/etapa1/enunciado.md) · [Etapa 2](docs/etapa2/enunciado.md) · Puesta en marcha:
[`SETUP.md`](SETUP.md) · Guía OLAP: [`docs/etapa2/guia.md`](docs/etapa2/guia.md) · Instrucciones para agentes:
[`AGENTS.md`](AGENTS.md)

## Servicios

| Servicio | Rol |
|----------|-----|
| `api` | Dominio HTTP (JWT, permisos RF17, rutas) |
| `db` | Fuente de verdad relacional (PostgreSQL) |
| `keycloak` | Identidad OIDC (realm `medicitas`) |
| `redis` | Caché de disponibilidad (RF7) |
| `seed` | Job one-shot de datos demo |
| `spark`, `airflow` | Jobs PySpark y DAG `etl_medicitas` |
| `hive-metastore`, `spark-thrift` | Catálogo Hive y HiveServer2 |
| `superset` | Dashboard con RLS por clínica (solo Thrift, nunca el OLTP) |

La API orquesta; la clínica de dominio se resuelve en PostgreSQL vía
`"Usuario"."idpSub"` = `sub` del token (invariante I5). En la capa analítica el
aislamiento es la RLS de Superset; el extractor lee todas las clínicas con una
cuenta de solo lectura.

## Arranque rápido

Etapa 1:

```bash
cp .env.example .env
docker compose up --build
curl -s http://localhost:8080/health
```

Etapa 2 (con la pila de Etapa 1):

```bash
./scripts/etapa2-up.sh          # build + salud de todo el Compose
# carga inicial o DAG; comandos exactos en docs/etapa2/guia.md
./scripts/etapa2-test.sh
```

Detalle de variables, tokens, pruebas y troubleshooting: [`SETUP.md`](SETUP.md)
y [`docs/etapa2/guia.md`](docs/etapa2/guia.md).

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
├── etapa2/               # Etapa 2 (código OLAP: jobs, control, ddl, airflow, superset, tests)
├── skills/               # Skills del proyecto (para agentes)
├── scripts/              # gate.sh, e2e-smoke.sh, etapa2-up/test/datos/bench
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
| [`docs/etapa2/arquitectura.md`](docs/etapa2/arquitectura.md) | Diagrama de componentes y camino de un registro |
| [`docs/etapa2/matriz-requisito-prueba.md`](docs/etapa2/matriz-requisito-prueba.md) | Matriz E2/SCD2/CA ↔ prueba ↔ evidencia |
| [`docs/etapa2/plan-trabajo.md`](docs/etapa2/plan-trabajo.md) | Reparto de la Etapa 2 (frentes EL/CR/MA) |
| [`docs/etapa2/enunciado.md`](docs/etapa2/enunciado.md) | Enunciado de la Etapa 2 |
| [`docs/harness/declaracion-ia.md`](docs/harness/declaracion-ia.md) | Declaración de uso de inteligencia artificial |

## Pruebas

```bash
./scripts/gate.sh                  # vet + unitarias + integración + Etapa 2
cd api && go test ./...            # unitarias (sin Docker)
./scripts/e2e-smoke.sh             # smoke end-to-end (12 fases, 125 comprobaciones)
./scripts/etapa2-test.sh           # suite Spark/infra en contenedor
```

La trazabilidad de Etapa 1 está en
[`docs/etapa1/informe-pruebas.md`](docs/etapa1/informe-pruebas.md); la de Etapa 2,
en [`docs/etapa2/matriz-requisito-prueba.md`](docs/etapa2/matriz-requisito-prueba.md).

## Entrega

- Etapa 1 y Etapa 2 se identifican por tag anotado (ver `git tag`).
- Video de defensa: pendiente de enlace público (MA-8).
- Exportación de Superset: el dashboard se versiona como script idempotente
  (`etapa2/superset/crear_dashboard.py`), decisión MA-D12; el `.zip` no se
  mantiene en git.

## Pregunta rectora (defensa)

> Dos recepcionistas reservan el último espacio de la agenda exactamente al
> mismo tiempo. ¿Qué hace el sistema, por qué y cómo se demuestra?

El diagrama del flujo está en
[`docs/etapa1/diagramas/rf9-reserva-cita.md`](docs/etapa1/diagramas/rf9-reserva-cita.md).

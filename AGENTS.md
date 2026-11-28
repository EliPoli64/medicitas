# AGENTS.md — MediCitas

Instrucciones operativas para cualquier agente (IA o persona) que trabaje en
este repositorio. El idioma del proyecto y de su documentación es **español**.

MediCitas es una plataforma SaaS multi-tenant de gestión de citas médicas:
API REST en Go (Gin), PostgreSQL con RLS, Keycloak para identidad y Redis
para la caché de disponibilidad. Es la Etapa 1 (OLTP) del curso de
Arquitectura e Ingeniería de Datos.

## Mapa del repositorio

```text
.
├── api/                    # API Go (módulos por dominio)
│   ├── cmd/server/         # arranque: cablea stores, caché y Keycloak
│   └── internal/
│       ├── <dominio>/      # identidad, permisos, clinicas, catalogo, agenda,
│       │                   # disponibilidad, citas, pacientes, notas,
│       │                   # auditoria, operacion
│       ├── platform/       # postgres, httpx, keycloak, availabilitycache,
│       │                   # availabilityversion, rlsctx
│       ├── httpapi/        # router: registra las rutas de cada módulo
│       └── testsupport/    # llaves JWKS, helpers HTTP, fixtures, dobles
├── db/migrations/          # Esquema, RLS, roles SQL y triggers (append-only)
├── seed/                   # Job one-shot: Keycloak + datos demo
├── id-provider/            # Realm de Keycloak versionado
├── docs/                   # Documentación (ver índice abajo)
│   ├── api/                # Contratos narrativos por dominio
│   ├── diagramas/          # Diagramas de secuencia (Mermaid)
│   └── http/               # Colecciones .http por requisito
├── scripts/                # e2e-smoke.sh, smoke-identidad.ps1
├── skills/                 # Skills de este proyecto (ver más abajo)
├── docker-compose.yml      # api + db + keycloak + redis + seed
└── spec.md                 # Enunciado del curso
```

## Comandos canónicos

```bash
# Levantar la pila (aplica migraciones y corre el seed)
cp .env.example .env
docker compose up --build

# Pruebas (desde api/, donde vive el módulo Go)
cd api
go test ./...                      # unitarias (sin Docker)
go test -tags=integration ./...    # integración (requiere la pila arriba)

# Smoke end-to-end (12 fases, resumen PASS/FAIL)
./scripts/e2e-smoke.sh
```

Si el host no tiene Go: `docker run --rm -v "$PWD/api:/src:z" -w /src golang:1.25-alpine go test ./...`.

## Convenciones que no se negocian

1. **I5 — el tenant sale de la BD.** La clínica efectiva viene de
   `"Usuario"."idpSub"`, nunca de `?clinicaId=` ni del claim del token. Se
   pide con `identidad.ClinicaFromContext`.
2. **Matriz RF17 en un solo lugar.** `internal/permisos` contiene la
   matriz; las rutas se protegen con `identidad.Secure(permisos.OpX)`.
3. **I4 — la duración la fija el servicio**, nunca el cuerpo de la petición.
4. **I6 — la bitácora es append-only.** Se inserta; nunca se actualiza ni se
   borra (triggers a nivel de motor). Las lecturas se registran **antes** de
   responder: sin rastro no se sirve el dato.
5. **I1/I2 — solapes prohibidos** con `EXCLUDE USING gist`; la API traduce
   `23P01` a `409`.
6. **I7/I8 — la caché se invalida después del COMMIT** y nunca cambia el
   resultado HTTP de una mutación ya confirmada.
7. **Los módulos no se importan entre sí.** Un dominio depende de
   `internal/platform` y de lo que se le inyecta; si hace falta algo de otro
   dominio, se inyecta una función (ver la invalidación por servicio).
8. **El README enlaza, no duplica.** La documentación vive en `docs/`.

## Definition of Done

Un cambio está terminado cuando incluye:

- código del módulo correspondiente (en `api/internal/<dominio>/`),
- pruebas unitarias y, si cambia un invariante, de integración,
- contrato actualizado en `docs/api/` y colección `.http` si hay rutas nuevas,
- `api/openapi/openapi.yaml` regenerada si cambió la API,
- documentación de `docs/` actualizada (diccionario de datos, diagramas) y
  `README.md` solo si cambió el flujo de uso,
- migraciones y seed en el mismo PR si cambió el esquema.

## Skills del proyecto

En `skills/` (formato `SKILL.md`, enlazados desde `.claude/skills/` y
`.opencode/skill/` para los agentes que losdetectan automáticamente):

| Skill | Para qué |
|-------|----------|
| `nuevo-endpoint` | Checklist completo al agregar un endpoint |
| `migracion-db` | Convenciones de migraciones, RLS y perfiles SQL |
| `pruebas` | Cómo correr y escribir pruebas; qué cubre cada suite |
| `multi-tenancy` | Reglas de aislamiento entre clínicas (I5) |
| `cache-disponibilidad` | Invalidación y validación de la caché (I7/I8) |
| `contrato-api` | Contratos, colecciones `.http` y OpenAPI |

## Índice de documentación

| Documento | Contenido |
|-----------|-----------|
| `docs/diccionario-datos.md` | Diccionario de datos: tabla, columna, tipo, reglas |
| `docs/api/*.md` | Contratos por dominio |
| `docs/arquitectura-etapa1.md` | Mapa de la arquitectura y avance por RF |
| `docs/modelo-datos.md` | Entidades y normalización (3FN) |
| `docs/esquema-er.md` | Diagrama ER |
| `docs/multi-tenancy.md`, `docs/rls.md` | Aislamiento entre clínicas |
| `docs/keycloak.md` | Realm, roles, tokens, contrato del seed |
| `docs/cache-disponibilidad.md` | Diseño de la caché |
| `docs/disponibilidad.md` | Cálculo de RF7/RF8 e índices con `EXPLAIN` |
| `docs/diagramas/*.md` | Diagramas de secuencia de los flujos críticos |
| `docs/informe-pruebas.md` | Trazabilidad RF/I ↔ pruebas |
| `docs/division-trabajo.md` | Reparto de responsabilidades |
| `SETUP.md` | Instalación y puesta en marcha paso a paso |
| `spec.md` | Enunciado del curso |

## Comandos de la base de datos

```bash
docker compose exec db psql -U medicitas -d medicitas   # superusuario
docker compose logs -f api                               # logs de la API
docker compose down -v                                  # reset completo (volumen incluido)
```

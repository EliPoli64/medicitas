# AGENTS.md — MediCitas

Instrucciones operativas para cualquier agente (IA o persona) que trabaje en
este repositorio. El idioma del proyecto y de su documentación es **español**.

MediCitas es una plataforma SaaS multi-tenant de gestión de citas médicas:
API REST en Go (Gin), PostgreSQL con RLS, Keycloak para identidad y Redis
para la caché de disponibilidad. Etapa 1 (OLTP) está entregada; Etapa 2
(capa analítica OLAP con Spark, Airflow y Superset) está en curso en la rama
`olap-dev`. Curso de Arquitectura e Ingeniería de Datos.

## Antes de empezar

1. Lee este archivo y luego [`docs/harness/LESSONS.md`](docs/harness/LESSONS.md)
   (errores que no se repiten).
2. Mira [`docs/harness/FEATURES.md`](docs/harness/FEATURES.md) (qué existe) y
   [`docs/harness/ROADMAP.md`](docs/harness/ROADMAP.md) (estado completo: rúbrica de Etapa 1, lo hecho, verificación y lo que falta).
3. Lee [`docs/harness/TESTING.md`](docs/harness/TESTING.md): el gate y qué no
   se puede probar.
4. `git status` y `git log --oneline -15`: rama actual y qué está sin commitear.
5. Skills: `skills/ponytail` aplica **siempre**. En Windows, si
   `.claude/skills/` son archivos de texto y no enlaces, mira
   [`SETUP.md`](SETUP.md#11-skills-de-agentes-linux-y-windows); las rutas de `skills/` funcionan
   igual leyéndolas directo.

## Mapa del repositorio

```text
.
├── api/                    # API Go (módulos por dominio)
│   ├── cmd/server/         # arranque: cablea stores, caché y Keycloak
│   └── internal/
│       ├── <dominio>/      # identidad, permisos, clinicas, catalogo, agenda,
│       │                   # disponibilidad, citas, pacientes, notas,
│       │                   # auditoria, operacion
│       ├── platform/       # audit, postgres, httpx, keycloak, availabilitycache,
│       │                   # availabilityversion, rlsctx
│       ├── httpapi/        # router: registra las rutas de cada módulo
│       └── testsupport/    # llaves JWKS, helpers HTTP, fixtures, dobles
├── db/migrations/          # Esquema, RLS, roles SQL y triggers (append-only)
├── seed/                   # Job one-shot: Keycloak + datos demo
├── id-provider/            # Realm de Keycloak versionado
├── docs/                   # Documentación (ver índice abajo)
│   ├── etapa1/             # Etapa 1 (OLTP): api/, diagramas/, http/ y guías
│   ├── etapa2/             # Etapa 2 (OLAP): contratos, DAG, Superset, ADR
│   └── harness/            # FEATURES, ROADMAP, LESSONS, TESTING (ambas etapas)
├── etapa2/                 # Etapa 2 (código): jobs/, control/, ddl/, tests/
├── scripts/                # gate.sh, link-skills.ps1, e2e-smoke.sh, smoke-identidad.ps1
├── skills/                 # Skills de este proyecto (ver más abajo)
├── .cursor/                # Regla siempre activa y subagentes (agents/)
└── docker-compose.yml      # api + db + keycloak + redis + seed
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
   matriz; las rutas se protegen con `identidad.Secure(permisos.OpX)` (permiso
   efectivo = intersección roles JWT y `"Usuario"."rolCodigo"`).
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
   dominio, se inyecta una función o un primitivo de `internal/platform`
   (invalidación de caché en `availabilitycache`, bitácora RF18 en
   `platform/audit`). `identidad` y `permisos` son el núcleo compartido. No
   quedan excepciones de cruce entre dominios: `api/internal/httpapi/arquitectura_test.go`
   falla ante cualquier import dominio→dominio fuera de `platform`, `identidad`
   y `permisos`.
8. **El README enlaza, no duplica.** La documentación vive en `docs/`.

## Presupuesto de contexto

1. **Coordinar, no hacer.** Si la tarea tiene más de 2 pasos, el chat principal
   es coordinador: delega cada paso a un subagente (uno por paso, en serie,
   nunca en paralelo sobre los mismos archivos) y conserva solo su reporte.
   Pasos mecánicos (docs, renombres, pruebas de tabla, config) van a
   `medicitas-step`; pasos difíciles (concurrencia, transacciones, parsing,
   un bug raro) van a `medicitas-hard`. Ambos están fijados en
   `.cursor/agents/`; no se lanza un subagente sin fijar ni variantes Fast.
2. **Briefing** = texto del paso + pistas de archivos + el gate. **Reporte** =
   máximo ~10 líneas: qué cambió, archivos, hash del commit, resultado del
   gate, bloqueos. Sin diffs ni logs pegados.
3. **Lectura estrecha.** Busca con `rg -n` y lee solo el rango necesario.
   No releas un archivo que acabas de editar.
4. **Comandos silenciosos.** Itera con `go test ./internal/<módulo>`; el gate
   completo una vez por paso, al final. Si falla, mira solo el primer error.
5. **Sin trabajo extra.** Sin pruebas ni verificaciones que el paso no pida.
6. **Estado corto.** Sin narración entre llamadas. Reporte final: una línea por
   paso (hash + una frase) y los pendientes.

## Gate (antes de cada commit)

```bash
./scripts/gate.sh          # vet + unitarias (+ integración si la pila está arriba) + Etapa 2
```

Verde completo o no hay commit. Sin Git Bash ni WSL, los comandos están dentro
del script.

## Bucle TDD

1. **Bug:** primero la prueba que falla por la razón reportada; córrela y
   mira cómo falla.
2. **Rojo → verde:** el cambio más pequeño que la pasa (`skills/ponytail`). Sin
   refactors de paso.
3. **Refactor** con todo en verde, en commit aparte.
4. **Feature:** la lógica va en una función pura que se prueba; el handler o el
   job quedan delgados. Nombra cada prueba con el requisito (`RF9`, `I5`,
   `E2-8`).
5. Lo que no se puede probar automático (tablero de Superset a ojo, hardware)
   se reporta como "no verificado".
6. **Commits** con `skills/commit-work`: Conventional Commits, uno por cambio
   lógico, sin `git add .`. Se commitea al terminar un bloque de trabajo, no
   paso a paso. Push solo cuando el equipo lo pide.

## Después de cada tarea

- Un error que costó tiempo → entrada en `docs/harness/LESSONS.md`.
- Comportamiento nuevo o cambiado → `FEATURES.md`. Lo que falta →
  `ROADMAP.md`. Patrón de prueba nuevo → `TESTING.md`.
- Cada archivo respeta su presupuesto de líneas: se reemplaza lo viejo en vez
  de acumular. El README no lleva avance.
## Definition of Done

Un cambio está terminado cuando incluye:

- código del módulo correspondiente (en `api/internal/<dominio>/`),
- pruebas unitarias y, si cambia un invariante, de integración,
- contrato actualizado en `docs/etapa1/api/` y colección `.http` si hay rutas nuevas,
- `api/openapi/openapi.yaml` regenerada si cambió la API,
- documentación de `docs/` actualizada (diccionario de datos, diagramas) y
  `README.md` solo si cambió el flujo de uso,
- migraciones y seed en el mismo PR si cambió el esquema.

## Skills del proyecto

En `skills/` (formato `SKILL.md`, enlazados desde `.claude/skills/` y
`.opencode/skill/` para los agentes que los detectan automáticamente):

| Skill | Para qué |
|-------|----------|
| `ponytail` | **Siempre activa**: el cambio mínimo y completo |
| `test-driven-development` | Ciclo rojo-verde-refactor |
| `commit-work` | Commits convencionales, atómicos y seguros |
| `golang-testing`, `golang-code-style` | Pruebas y estilo en Go |
| `bash-defensive-patterns` | Scripts de `scripts/` y arranque |
| `nuevo-endpoint` | Checklist completo al agregar un endpoint |
| `migracion-db` | Convenciones de migraciones, RLS y perfiles SQL |
| `pruebas` | Cómo correr y escribir pruebas; qué cubre cada suite |
| `multi-tenancy` | Reglas de aislamiento entre clínicas (I5) |
| `cache-disponibilidad` | Invalidación y validación de la caché (I7/I8) |
| `contrato-api` | Contratos, colecciones `.http` y OpenAPI |
| PStack (subconjunto) | `poteto-mode`, `tdd`, `unslop`, `technical-writing`, `principle-*` — ver `skills/pstack-NOTICE.md` |

## Índice de documentación

| Documento | Contenido |
|-----------|-----------|
| `docs/etapa1/diccionario-datos.md` | Diccionario de datos: tabla, columna, tipo, reglas |
| `docs/etapa1/api/*.md` | Contratos por dominio |
| `docs/etapa1/arquitectura.md` | Mapa de la arquitectura y avance por RF |
| `docs/etapa1/modelo-datos.md` | Entidades y normalización (3FN) |
| `docs/etapa1/esquema-er.md` | Diagrama ER |
| `docs/etapa1/multi-tenancy.md`, `docs/etapa1/rls.md` | Aislamiento entre clínicas |
| `docs/etapa1/keycloak.md` | Realm, roles, tokens, contrato del seed |
| `docs/etapa1/cache-disponibilidad.md` | Diseño de la caché |
| `docs/etapa1/disponibilidad.md` | Cálculo de RF7/RF8 e índices con `EXPLAIN` |
| `docs/etapa1/diagramas/*.md` | Diagramas de secuencia de los flujos críticos |
| `docs/harness/*.md` | Harness: qué existe, qué falta, lecciones, pruebas |
| `docs/etapa1/informe-pruebas.md` | Trazabilidad RF/I ↔ pruebas |
| `docs/etapa1/division-trabajo.md` | Reparto de responsabilidades |
| `docs/etapa2/decisiones.md` | Decisiones técnicas (ADR) de la Etapa 2 y sus trade-offs |
| `docs/etapa2/plan-trabajo.md` | Reparto de la Etapa 2 (frentes EL/CR/MA) |
| `docs/etapa2/guia.md` | Guía operativa de la Etapa 2 (comandos, CA1) |
| `SETUP.md` | Instalación y puesta en marcha paso a paso |
| `docs/etapa2/enunciado.md` | Enunciado de la Etapa 2 (OLAP) |
| `docs/etapa1/enunciado.md` | Enunciado de la Etapa 1 (OLTP) |

## Comandos de la base de datos

```bash
docker compose exec db psql -U medicitas -d medicitas   # superusuario
docker compose logs -f api                               # logs de la API
docker compose down -v                                  # reset completo (volumen incluido)
```

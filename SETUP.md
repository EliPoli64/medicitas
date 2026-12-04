# SETUP — MediCitas

Guía de instalación y puesta en marcha. El [README](README.md) tiene el
resumen; este documento es el procedure completo.

## 1. Requisitos

| Herramienta | Versión | Para qué |
|-------------|---------|----------|
| Docker + Compose | 24+ (plugin `docker compose`) | Toda la pila |
| Go | 1.25 (opcional) | Compilar y probar la API fuera del contenedor |
| curl + jq | cualquiera | Obtener tokens y probar endpoints |
| Python | 3.11+ (opcional) | Solo para ejecutar el seed fuera del contenedor |

Puertos que usa la pila:

| Servicio | Puerto | Nota |
|----------|--------|------|
| API | 8080 | `API_PORT` |
| PostgreSQL | 5432 | `POSTGRES_PORT` |
| Keycloak | 6767 | `KC_HTTP_PORT` |
| Redis | 6379 | `REDIS_PORT` |

Postgres y Redis se publican solo en `127.0.0.1` del host (no en todas las
interfaces). El contenedor `api` corre como uid `10001` y expone un healthcheck
en `/health`. Si un puerto está ocupado, cámbialo en `.env` (el compose lo
respeta).

## 2. Configuración

```bash
cp .env.example .env
```

Variables que conviene revisar antes de levantar nada:

| Variable | Por defecto | Para qué |
|----------|-------------|----------|
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `medicitas` / `cambiar_en_local` / `medicitas` | Superusuario: migraciones y semilla |
| `APP_DB_USER` / `APP_DB_PASSWORD` | `medicitas_app` / `medicitas_app` | Rol con el que entra la API (RLS) |
| `KC_CLIENT_ID` | `api` | Client esperado en `azp`/`aud` del JWT que consume la API |
| `KC_BOOTSTRAP_ADMIN_USERNAME` / `KC_BOOTSTRAP_ADMIN_PASSWORD` | `admin` / `cambiar_en_local` | Admin de master: solo Keycloak y seed (no va al contenedor `api`) |
| `KC_ADMIN_CLIENT_ID` / `KC_ADMIN_CLIENT_SECRET` | `api-admin` / `medicitas-api-admin-dev` | Cuenta de servicio de la API (RF1/RF2, Admin API del realm) |
| `KC_REALM` | `medicitas` | Realm de la aplicación |
| `KC_ISSUER_URL` | `http://localhost:6767/realms/medicitas` | `iss` de los tokens (lo ve el cliente) |
| `KC_JWKS_URL` | `http://keycloak:6767/realms/medicitas/protocol/openid-connect/certs` | Llaves públicas (nombre DNS interno) |
| `SEED_VERSION` | `demo-v1` | Versión de la semilla; cambiarlo fuerza una resiembra |
| `SEED_USER_PASSWORD` | `cambiar_en_local` | Password de los usuarios que crea el seed |
| `REDIS_PORT` | `6379` | Caché de disponibilidad (RF7) |

> `KC_ISSUER_URL` y `KC_JWKS_URL` son distintos a propósito: el `iss` del
> token es el host que ve el cliente (`localhost`), y las llaves se leen con
> el nombre interno del compose (`keycloak`). Cambiar uno sin el otro rompe
> la validación de tokens.

## 3. Levantar la pila

```bash
docker compose up --build
```

En orden:

1. **db** arranca PostgreSQL y ejecuta `db/migrations/*.sql` (solo si el
   volumen está vacío).
2. **keycloak** importa el realm versionado en
   `id-provider/import/medicitas-realm.json`.
3. **redis** levanta la caché.
4. **seed** (job one-shot) espera a que db y keycloak estén sanos, aplica las
   migraciones que falten y carga la semilla. Termina con código 0.
5. **api** arranca cuando el seed terminó bien.

Comprobar que todo está arriba:

```bash
curl -s http://localhost:8080/health   # {"status":"OK"}
curl -s http://localhost:8080/ready    # {"status":"OK"}
docker compose ps
```

## 4. Datos de prueba

El seed crea 13 usuarios en Keycloak, 3 clínicas, 6 profesionales, 12
pacientes y 30 citas (fechas relativas al día de ejecución).

| Usuario | Password | Rol | Clínica |
|---------|----------|-----|---------|
| `plat-admin` | `plat123` | `adm-plataforma` | — |
| `recep-norte` | `recep123` | `recepcion` | `clinica-norte` |
| `dr-…`, `admin-…` | `SEED_USER_PASSWORD` | según el caso | varias |

Detalle completo: [`seed/README.md`](seed/README.md).

## 5. Token y primeras peticiones

```bash
TOKEN=$(curl -s -X POST "http://localhost:6767/realms/medicitas/protocol/openid-connect/token" \
  -d "client_id=api" -d "username=recep-norte" -d "password=recep123" -d "grant_type=password" \
  | jq -r .access_token)

curl -s http://localhost:8080/me -H "Authorization: Bearer $TOKEN"
curl -s http://localhost:8080/permisos -H "Authorization: Bearer $TOKEN"
curl -s http://localhost:8080/pacientes -H "Authorization: Bearer $TOKEN"
```

`/me` devuelve el `usuarioId`, el `clinicaIdentificador` y el `rolCodigo`
**de la base de datos** (no del token). `/pacientes` lista solo la clínica
del usuario: `?clinicaId=` se ignora.

Colecciones de peticiones por requisito: [`docs/etapa1/http/`](docs/etapa1/http/).

## 6. Desarrollo de la API

```bash
cd api
go build ./...
go test ./...                        # unitarias (sin Docker)
go vet ./...
```

Recargar sin reconstruir la imagen:

```bash
docker compose up -d --build api && docker compose logs -f api
```

### Swagger (documentación interactiva)

Con la API arriba:

```
http://localhost:8080/swagger/index.html
```

`GIN_MODE` por defecto es `release`. La UI se habilita solo con
`SWAGGER_ENABLED=1`; por defecto no se expone. La especificación vive en
[`api/openapi/openapi.yaml`](api/openapi/openapi.yaml).

## 7. Pruebas

Todo junto, antes de cada commit (vet, unitarias, integración si la pila está
arriba, y las pruebas de Etapa 2): `./scripts/gate.sh`. Lee `POSTGRES_PORT` de
`.env` para no correr contra otra base del host.

```bash
# 1) Unitarias (no necesitan Docker)
cd api && go test ./...

# 2) Integración (la pila debe estar arriba)
cd api && go test -tags=integration ./...

# 3) Smoke end-to-end (12 fases, resumen PASS/FAIL)
./scripts/e2e-smoke.sh
./scripts/e2e-smoke.sh --up       # además levanta la pila y espera /ready
./scripts/e2e-smoke.sh --with-go  # añade unitarias e integración al final

# 4) Etapa 2 (Spark en contenedor; detalle en docs/etapa2/guia.md)
./scripts/etapa2-up.sh && ./scripts/etapa2-test.sh          # Git Bash / Linux
# PowerShell: .\scripts\etapa2-up.ps1 ; .\scripts\etapa2-test.ps1
```

Variables de entorno que usan las pruebas de integración (con valores por
defecto): `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`,
`REDIS_ADDR`, `REDIS_PASSWORD`, `REDIS_DB`, `API_BASE`, `KC_TOKEN_URL`.
**`DB_PORT` por defecto es 5432** (como en `.env.example`); debe ser igual a
`POSTGRES_PORT` de tu `.env` si lo cambiaste. `scripts/gate.sh` y
`scripts/e2e-smoke.sh` ya leen ese valor del archivo; si corres `go test` a
mano, exporta `DB_PORT` en consecuencia.

El smoke `scripts/e2e-smoke.sh` corre en Linux, macOS (bash 3.2, `date` BSD) y
Git Bash: las fechas las calcula el Postgres de la pila, no el host.
**Windows (Git Bash):** hace falta `jq` (`winget install jqlang.jq`) en el
`PATH` de la sesión. El smoke usa `--data-binary @archivo` para el cuerpo POST
y `jq --rawfile` para comparar respuestas sin pasar UTF-8 por argv ni por la
consola Win32; con eso las 125 comprobaciones pasan igual que en Linux/macOS.
`gate.sh` y `go test` no dependen de ese truco.

Sin Go en el host:

```bash
docker run --rm -v "$PWD/api:/src:z" -w /src golang:1.25-alpine go test ./...
docker run --rm --add-host=host.docker.internal:host-gateway \
  -e DB_HOST=host.docker.internal -e DB_PORT="${POSTGRES_PORT:-5432}" -e DB_PASSWORD="$POSTGRES_PASSWORD" \
  -e REDIS_ADDR=host.docker.internal:6379 -e API_BASE=http://host.docker.internal:8080 \
  -e KC_TOKEN_URL=http://host.docker.internal:6767/realms/medicitas/protocol/openid-connect/token \
  -v "$PWD/api:/src:z" -w /src golang:1.25-alpine go test -tags=integration ./...
```

(`--network host` no alcanza los puertos publicados en Docker Desktop; `./scripts/e2e-smoke.sh --with-go` ya arma este comando con los puertos del `.env`.)

## 8. Problemas frecuentes

| Síntoma | Causa y solución |
|---------|------------------|
| `/ready` devuelve `DOWN` con "postgres no disponible" | La API entra antes que la base: `docker compose logs db` y `docker compose restart api` |
| `/ready` devuelve "falta KC_ISSUER_URL o KC_JWKS_URL" | Variables ausentes en `.env`: copia `.env.example` y reinicia `api` |
| Keycloak no responde en 6767 | El primer arranque tarda (importa el realm): `docker compose logs -f keycloak` hasta ver "started" |
| La API reinicia en bucle | El seed falló: `docker compose logs seed` (debe salir con código 0) |
| `401 token inválido o ausente` | Token expirado o `iss` distinto de `KC_ISSUER_URL`: pide uno nuevo |
| `403 usuario no registrado en el sistema` | El `sub` del token no tiene fila en `"Usuario"`: usa un usuario del seed |
| La caché parece no invalidarse | `AgendaVersion` no cambió: revisa que la mutación pase por la API (un `INSERT` directo dispara los triggers, pero no el epoch de Redis) |
| Redis caído | La API sigue funcionando: calcula la disponibilidad desde PostgreSQL. En los logs: "caché de disponibilidad deshabilitada" |
| Faltan datos de la semilla | `docker compose down -v && docker compose up --build` (resiembra desde cero) |
| La semilla no vuelve a correr | Es idempotente por `SEED_VERSION`: cambia ese valor en `.env` para forzar una nueva versión |

## 9. Reset completo

```bash
docker compose down -v      # borra el volumen de PostgreSQL y los contenedores
docker compose up --build  # reconstruye, aplica migraciones y siembra
```

## 10. Referencia rápida

```bash
docker compose ps                 # estado
docker compose logs -f api        # logs de la API
docker compose logs -f db         # logs de PostgreSQL
docker compose exec db psql -U medicitas -d medicitas   # consola SQL
docker compose exec redis redis-cli                     # consola de Redis
docker compose restart api        # reiniciar solo la API
docker compose down -v            # reset completo
```

## 11. Skills de agentes (Linux y Windows)

Las skills viven en `skills/`; los agentes las buscan también en
`.claude/skills/` y `.opencode/skill/` (enlaces a `skills/`). Cursor usa
`.cursor/rules/medicitas.mdc` y puede leer `skills/` directo.

| Sistema | Qué hacer |
|---------|-----------|
| **Linux / macOS** | Nada tras el clone: `core.symlinks` ya es `true` y git crea los enlaces. |
| **Windows** | Tras clone o pull: `powershell -ExecutionPolicy Bypass -File scripts/link-skills.ps1` (junctions/hardlinks, sin admin; también enlaza `CLAUDE.md` y `GEMINI.md` a `AGENTS.md`). O Modo desarrollador + `git config core.symlinks true` y re-checkout de `.claude` y `.opencode`. Si no aplica, lee `skills/<nombre>/SKILL.md` (AGENTS.md y la regla de Cursor apuntan ahí). |

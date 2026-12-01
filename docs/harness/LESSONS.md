# Lessons

Una entrada por error que costó tiempo. La más nueva al final. Formato:

```
## AAAA-MM-DD — título corto
Síntoma: qué se vio.
Causa: por qué pasó.
Arreglo: qué cambió.
Guard: la prueba o regla que lo mantiene arreglado.
```

Presupuesto: ~120 líneas. Se reemplazan las entradas obsoletas en vez de acumular.

## 2026-11-28 — Pruebas de integración contra otra base
Síntoma: `go test -tags=integration` corría contra el Postgres de otro proyecto del host.
Causa: `DB_PORT` por defecto es 5432; si `POSTGRES_PORT` en `.env` difiere y no exportas `DB_PORT`, el puerto no coincide.
Arreglo: `DB_PORT` debe igualar `POSTGRES_PORT`; `scripts/gate.sh` y `scripts/e2e-smoke.sh` lo leen de `.env`. SETUP.md §7 y TESTING.md lo documentan.
Guard: `./scripts/gate.sh`; a mano, exporta `DB_PORT` alineado con `.env`.

## 2026-12-01 — Integración en contenedor sin el repo montado
Síntoma: `TestMigraciones_05a07SeReaplicanSinError` fallaba con `no such file or directory: ../../../../db/migrations/05_...` aunque la migración existía.
Causa: al no haber Go en el host se corre `golang:1.25-alpine` montando solo `api/`; la prueba lee `db/migrations` por ruta relativa al repositorio.
Arreglo: montar la raíz del repo en `/src` y trabajar en `/src/api` (`-v "$PWD:/src:z" -w /src/api`).
Guard: si el gate se corre con la imagen de Go, montar el repositorio completo; `TestIntegrationRLS` además necesita la API arriba (se omite con `--sin-integracion`).

## 2026-11-28 — El smoke e2e falla solo en Windows (UTF-8)
Síntoma: `e2e-smoke.sh` en Git Bash (Windows): 124 de 125; falla RF15 (nota con `ó`).
Causa: `curl.exe`/`jq.exe` transcodifican UTF-8 al pasar JSON por `-d "$body"` o al tubear la respuesta a `jq -r` vía consola Win32.
Arreglo: en `req()`, cuerpo con `--data-binary @$TMP/req.json`; en `want_jq()`, comparar con `jq --rawfile` leyendo `$BODY_FILE` y el esperado desde disco.
Guard: no volver a `curl -d "$body"` ni a `printf … | jq -r` para aserciones; probar RF15 en Git Bash tras cambios al smoke.

## 2026-11-28 — TestAgendaVersionIncrementoCreaFilaSiFalta intermitente
Síntoma: falló una vez en el gate; en 27 corridas no se reprodujo; el código es determinista.
Causa: identificadores únicos del reloj (`UnixNano`, `Unix()%1e6`) colisionan entre procesos en paralelo contra un mismo Postgres.
Arreglo: `fixtures.Sufijo()` (`crypto/rand`) en los fixtures de integración.
Guard: nunca construir identificadores únicos de prueba a partir del reloj.

## 2026-11-28 — Keycloak 500 tras recrear solo db
Síntoma: tras `docker compose up -d db`, integración falla con 500 al pedir token.
Causa: Keycloak comparte Postgres; el pool tarda en recuperarse.
Arreglo: reinicia `keycloak` o espera y reintenta una vez.
Guard: no asumir tokens inmediatos tras reset parcial de la base.

## 2026-11-28 — Migración nueva sin rebuild del seed
Síntoma: `docker compose run --rm seed` no aplica un `db/migrations/NN` recién agregado.
Causa: las migraciones van horneadas en la imagen del servicio `seed`.
Arreglo: `docker compose build seed` antes de volver a correr el seed.
Guard: todo cambio en `db/migrations/` exige rebuild de `seed`.

## 2026-11-28 — Las skills no llegan a Windows
Síntoma: `.claude/skills/*` eran archivos de texto con una ruta, no skills.
Causa: sin admin ni Modo desarrollador, git no crea symlinks (`core.symlinks=false`) y los deja como texto.
Arreglo: `scripts/link-skills.ps1` los cambia por junctions/hardlinks y marca `skip-worktree`.
Guard: SETUP.md §11; las rutas de `skills/` se pueden leer directo.

## 2026-11-28 — `spec.md` dejó de ser el enunciado de Etapa 1
Síntoma: cuatro documentos de Etapa 1 enlazaban un `spec.md` que ahora es el de Etapa 2.
Causa: `olap-dev` reemplazó el archivo al agregar la spec nueva.
Arreglo: el original vive en `docs/enunciado-etapa1.md` y los enlaces apuntan ahí.
Guard: tabla de documentación de AGENTS.md distingue ambos enunciados.

## 2026-11-28 — `gofmt -w` masivo tocó 41 archivos
Síntoma: formatear "un directorio" modificó 41 archivos, varios de otra persona.
Causa: `gofmt -w internal` cubre todo el árbol; en Windows el CRLF de la copia de trabajo hace que `gofmt -l` marque de más.
Arreglo: revertido con `git checkout -- api`; luego `gofmt -w` en bloque con LF en índice y sin cambios paralelos (`gofmt -l` vacío).
Guard: antes de `gofmt -w` sobre `api/cmd` o `api/internal`, `gofmt -l` debe estar vacío y el equipo sin edits abiertos.

## 2026-11-28 — Keycloak 26: permisos mínimos de `api-admin`
Síntoma: el seed o la integración fallan al provisionar usuarios con 403 en Admin REST.
Causa: el service account necesita roles de cliente en `realm-management`, no el admin de `master`.
Arreglo: `api-admin` con `client_credentials` y solo `manage-users` + `view-realm` en `realm-management`.
Guard: RF1/RF2 en smoke; no ampliar roles del service account sin justificar.

## 2026-11-28 — `seed` en volumen ya existente no reimporta el realm
Síntoma: cambios en `id-provider/` no aparecen tras `docker compose run --rm seed` sin borrar volumen.
Causa: Keycloak `--import-realm` omite realms que ya existen en Postgres.
Arreglo: el job `seed` sincroniza clientes y realm de forma idempotente además del import inicial.
Guard: tras editar el realm, correr `seed` (rebuild de imagen si cambió el Dockerfile); reset con `down -v` solo si hace falta import limpio.

## 2026-11-28 — Migración no reaplicable rompe la instalación limpia
Síntoma: en un clon nuevo el job `seed` salía con 1: `relation BloqueoSinSolapeProfesional already exists` (mig. 07).
Causa: la imagen `db` aplica 01–07 en el initdb y el seed reaplica las que no se auto-registran en `ops.Migracion` (05–07); `ADD CONSTRAINT` simple no es reaplicable. En el entorno de desarrollo no se veía porque la BD se migró de forma incremental.
Arreglo: constraint dentro de `DO` con `IF NOT EXISTS`; `TestMigraciones_05a07SeReaplicanSinError`.
Guard: toda migración nueva debe correr dos veces sin error; antes de cerrar un cambio de esquema, `down -v` + `up --build` en un clon limpio.

## 2026-11-28 — Archivos con CRLF o BOM no corren
Síntoma: `scripts/gate.sh` creado con CRLF; AGENTS.md salió con BOM tras `Set-Content`.
Causa: en Windows las herramientas de edición y `Set-Content` escriben CRLF, UTF-16 o BOM.
Arreglo: se normalizan a UTF-8 sin BOM y LF tras escribir; `.gitattributes` fija LF en `*.sh`, `*.md`, `*.mdc`.
Guard: `bash -n scripts/*.sh`; nunca `Set-Content`/`Out-File` para texto del repo.

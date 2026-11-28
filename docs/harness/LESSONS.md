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

## 2026-11-28 — El smoke e2e falla solo en Windows
Síntoma: `e2e-smoke.sh` en Git Bash (Windows): 124 de 125; falla la nota con tilde (RF15).
Causa: `jq.exe` estropea UTF-8; las fechas ya se calculan en Postgres (portable en Linux, macOS con bash 3.2 y Git Bash).
Arreglo: ninguno en código; límite del entorno. SETUP.md §7.
Guard: smoke completo en Linux, macOS o WSL; en Windows Git Bash queda una comprobación conocida.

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
Causa: `gofmt -w internal` cubre todo el árbol; `gofmt -l` previo solo miraba un paquete.
Arreglo: revertido con `git checkout -- api`; el gate no revisa `gofmt` (en Windows marca todo por el CRLF de las copias de trabajo).
Guard: nunca `gofmt -w` sobre `internal`; formatear en bloque solo cuando nadie tenga cambios abiertos, y con `gofmt -l <paquete>` primero.

## 2026-11-28 — Archivos con CRLF o BOM no corren
Síntoma: `scripts/gate.sh` creado con CRLF; AGENTS.md salió con BOM tras `Set-Content`.
Causa: en Windows las herramientas de edición y `Set-Content` escriben CRLF, UTF-16 o BOM.
Arreglo: se normalizan a UTF-8 sin BOM y LF tras escribir; `.gitattributes` fija LF en `*.sh`, `*.md`, `*.mdc`.
Guard: `bash -n scripts/*.sh`; nunca `Set-Content`/`Out-File` para texto del repo.

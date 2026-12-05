# Roadmap — estado completo del proyecto

Fuente única del estado para futuros chats: qué está hecho, cómo se verificó,
qué decisiones siguen abiertas y qué falta. Al terminar algo de "Falta" se
mueve a "Hecho" (y a `FEATURES.md` si es comportamiento). Actualizado:
2026-12-03, rama `olap-dev`. Enunciados: [`docs/etapa1/enunciado.md`](../etapa1/enunciado.md)
y [`docs/etapa2/enunciado.md`](../etapa2/enunciado.md). Este archivo es la excepción al presupuesto de
líneas: concentra el estado a propósito.

## 1. Dónde estamos

| Frente | Estado |
|--------|--------|
| Etapa 1 (OLTP, rúbrica §14) | Entregada y endurecida; sigue cumpliendo la rúbrica (sección 2) |
| Etapa 2 (OLAP) | Integrada y verificada de punta a punta (DAG, catálogo, dashboard/RLS y CA2); pendientes visuales y MA-8 (video/defensa) |
| Rama | `olap-dev`; `main` no se toca. Push solo cuando el equipo lo pide |
| Verificación | `./scripts/gate.sh` (exige pila; marca NO DEMOSTRADO si omite integración/Spark); smoke 125/125; 326 funciones `Test`, 11 migraciones, 32 rutas OpenAPI / 40 operaciones |

Reglas vigentes: no tocar la defensa de Etapa 1; no commitear `docs/PY-Etapa2-OLAP.pdf`;
no recrear `medicitas-olap`; sin MinIO, Kafka, Neo4j ni Hive como motor; las
decisiones de diseño de Etapa 2 las cierra Matías.

## 2. Rúbrica de Etapa 1: cumplimiento y evidencia

| Criterio (peso) | Estado | Evidencia principal |
|-----------------|--------|---------------------|
| Modelo (7) | Cumple | 3FN, `docs/etapa1/modelo-datos.md`, `docs/etapa1/diccionario-datos.md`, `docs/etapa1/esquema-er.md`, migraciones 01–07 |
| Funcionalidad (10) | Cumple | 21 RF; contratos `docs/etapa1/api/`, OpenAPI, colecciones `docs/etapa1/http/`; smoke 125/125 |
| Multi-tenancy (9) | Cumple | I5: tenant desde la BD; RLS en cada tabla; `docs/etapa1/multi-tenancy.md`, `docs/etapa1/rls.md` |
| Transacciones y concurrencia (12) | Cumple, reforzado | I1–I3 con `EXCLUDE` y candado de agenda (mig. 07); I7/I8 caché tras COMMIT; carrera cita/bloqueo cerrada |
| Identidad delegada (7) | Cumple, reforzado | JWT RS256 con `azp`/`aud`, JWKS en cerrado, RF17 = token ∩ rol en BD, `api-admin` de mínimo privilegio |
| Protección de datos y auditoría (8) | Cumple, reforzado | I6 append-only por triggers; lecturas auditadas antes de responder; EXECUTE del esquema `app` acotado; errores 500 genéricos |
| Caché (6) | Cumple | Redis, invalidación tras COMMIT, `docs/etapa1/cache-disponibilidad.md` |
| Pruebas e índices (6) | Cumple | `docs/etapa1/informe-pruebas.md` (RF/I ↔ prueba); I1–I8 con prueba nombrada; `EXPLAIN` en `docs/etapa1/disponibilidad.md` |
| Módulo de grupo (5) | Cumple | Módulos por dominio; `TestArquitectura_ModulosNoSeImportanEntreSi` sin excepciones |
| Argumentación y defensa (15) | A cargo del equipo | `docs/etapa1/diagramas/`, `docs/etapa1/arquitectura.md`, `docs/etapa1/division-trabajo.md` |
| Profesionalidad (15) | Cumple | Skills locales, harness, commits convencionales, README que enlaza, Swagger opcional |

Criterios de aceptación 1–7: "levanta solo" con `docker compose up --build`
(seed y `api-admin` incluidos) y "las pruebas corren" (`go test ./...`,
`-tags=integration`, smoke). Verificación en clon limpio: ver sección 4.

## 3. Hecho en la ronda de auditoría (commits locales sobre `4aed242`)

Los 12 anteriores (`63cd8d6..4aed242`) ya están publicados en `origin/olap-dev`.
Los siguientes están **sin push**.

| Commit | Qué |
|--------|-----|
| `d4827a9` | Smoke portable y sin corrupción UTF-8 en Windows (RF15 vuelve a pasar; `--data-binary @file`, `jq --rawfile`) |
| `f12a8d1` | JWT: `azp` o `aud` deben ser `KC_CLIENT_ID`; JWKS expira a 10 min y falla cerrado si no refresca |
| `9c5b0e4` | RF17 real: permiso efectivo = token ∩ `"Usuario".rolCodigo`; `/permisos` y "solo propio" salen del rol en BD |
| `a330e38` | Keycloak `api-admin` (client_credentials, `manage-users` + `view-realm`); redirect URIs acotadas; Compose: Postgres/Redis en loopback, API no-root, `GIN_MODE=release`, healthcheck, Swagger con `SWAGGER_ENABLED=1` |
| `2238211` | Mig. 07: candado por agenda (I3 sin TOCTOU), validación al cambiar horarios, `EXCLUDE` de bloqueos, EXECUTE mínimo en `app` |
| `2c84f07` | Refactor: cero imports entre dominios (invalidación en `platform/availabilitycache`, RF18 en `platform/audit`), `httpx.BindJSON`, archivos divididos, `gofmt` |
| `a8fe4c2` | Harness sincronizado tras cerrar pendientes |
| (fix) | Mig. 07 reaplicable: el clon limpio fallaba en el seed; prueba `TestMigraciones_05a07SeReaplicanSinError` |
| (docs) | Esta ronda: contratos, diseño, skills, `informe-pruebas.md` y este roadmap alineados con el código (ver `FEATURES.md`) |

Rondas anteriores publicadas (resumen): flake de fixtures (`a008471`, ids con
`crypto/rand`), timeouts y límite de cuerpo (`a50bcd8`), mig. 06 reprogramación
enlazada (`8c78189`), smoke portable (`46f71cc`), Compose en loopback (`d1b399b`),
prueba de arquitectura (`3bfa546`), skills y harness (`bf3626b`, `7ea9f7c`,
`4d9eb3c`, `d1a2c1e`), datos de control Etapa 2 (`6cf5dac`).

### Detalle técnico que conviene recordar

- **Migraciones:** 06 `CitaReprogramadaEnlazada` (diferida: `reprogramada` exige cita hija con `citaOrigenId`; P0001 → 400) y `search_path` fijo; 07 candado `pg_advisory_xact_lock` por (clínica, profesional), `app."validarCitasTrasCambioHorario"` (P0001 → 409), `BloqueoSinSolapeProfesional` (23P01 → 409), EXECUTE revocado a PUBLIC y re-otorgado solo donde hace falta.
- **Entorno:** `KC_CLIENT_ID` (def. `api`), `KC_ADMIN_CLIENT_ID`/`KC_ADMIN_CLIENT_SECRET` (si el secreto va vacío, cae a las credenciales del bootstrap), `SWAGGER_ENABLED`, `DB_PORT` en pruebas de integración (debe igualar `POSTGRES_PORT`; en la máquina de Matías es 5433).
- **HTTP:** cuerpo > 1 MiB → **400** (no 413) con detalle seguro; `http.Server` con timeouts; 500 sin detalles internos.
- **Windows:** `core.autocrlf=true` (los avisos LF son inocuos); symlinks de skills con `scripts/link-skills.ps1`; si `git add` rompe un enlace (120000) o el +x de `gate.sh`, corregir con `git update-index --cacheinfo` / `--chmod=+x` en commit hacia delante.

## 4. Verificación (último estado conocido)

| Chequeo | Resultado |
|---------|-----------|
| `./scripts/gate.sh` (vet + unitarias + integración + Etapa 2) | verde sobre el código final |
| `scripts/e2e-smoke.sh` | 125/125 con la pila OLAP arriba (2026-12-03) |
| Etapa 2 Spark (`etapa2-test`) | 96 OK; 3 tests de socket rerun con SELinux deshabilitado (Fedora) |
| Instalación en clon limpio (`down -v`, proyecto Compose aparte, puertos alternos) | OK tras corregir la mig. 07 (no era reaplicable); seed OK y smoke 125/125 en el clon |
| Superset a ojo, hardware | no verificado (no es automático) |

Para repetirlo: clonar, `cp .env.example .env` (puertos alternos si hay otra pila), `docker compose -p mc_clean up --build -d`, luego el smoke con `COMPOSE_PROJECT_NAME=mc_clean` (el smoke toma `API_PORT` y `KC_HTTP_PORT` del `.env`).

## 5. Etapa 2 (OLAP)

### Antes de escribir el pipeline

| Tarea | Estado |
|-------|--------|
| Compose base del docente (Spark, Metastore, Thrift, Superset): pedirlo en Discord | pendiente; **MA-1 lite** propio ya en repo (`spark` + vols + `etl-init`) |
| Fechas de entrega y defensa (Discord) | pendiente |
| Reparto del trabajo entre los tres | propuesto en [`docs/etapa2/plan-trabajo.md`](../etapa2/plan-trabajo.md) |
| Tag o commit de la Etapa 1 | `etapa1-v1.0` → `origin/master` (`8210d3f`); Etapa 2: `etapa2-v1.0` en `olap-dev` |

### Avance por frente (unidades del plan)

Medido sobre los IDs de [`plan-trabajo.md`](../etapa2/plan-trabajo.md) (cerrada / parcial / sin empezar):

| Persona | Cerradas | Parcial | Sin empezar | Aprox. |
|---------|----------|---------|-------------|--------|
| Elías (EL) | 7 | 0 | 0 | 100 % |
| Cristian (CR) | 8 | 0 | 0 | 100 % (CR-1…CR-8 cerrados e integrados con la infraestructura MA) |
| Matías (MA) | 7 | 1 | 0 | ≈88 % (solo MA-8 parcial: video/defensa) |

**Avance (Elías):** EL-1…EL-7 cerrados. EL-5 deja
`scripts/etapa2-datos.sh` (seed + invariantes: 3 clínicas, 4 especialidades,
2+ periodos, pacientes `PAC-*`). EL-7/E2-12 queda medido en
[`informe.md`](../etapa2/rendimiento/informe.md): 5 000 000 de hechos, 5 corridas,
mediana 448 ms → 169 ms con poda de particiones. EL-6 cerró con la pila OLAP
arriba: `gate.sh` (vet + unitarias + integración) y `e2e-smoke.sh` 125/125; la
suite Spark dio 96 OK y los 3 casos de socket se rerun con SELinux deshabilitado
(ver [`TESTING.md`](TESTING.md)).

**Avance (Matías):** MA-1…MA-7 cerrados. La integración con CR está hecha
(I-1…I-4): catálogo compartido, corrida completa del DAG en dos modos,
dashboard/RLS revalidados sobre hechos del pipeline (la fixture quedó como
ayuda de pruebas) y CA2 por la API. Ver
[`matriz-requisito-prueba.md`](../etapa2/matriz-requisito-prueba.md).

**Siguiente bloque (Matías):** MA-8 (video/defensa). El documento de
decisiones (I-6) está en [`docs/etapa2/decisiones.md`](../etapa2/decisiones.md)
y la auditoría contra la spec se presentó el 2026-12-03.

**Bloqueo:** ninguno entre frentes. La corrida completa del DAG está verificada
(`test_E2_6_*`); `extraer` real leyó 1634 en la última corrida.

**Pendientes abiertos (sin maquillar):**
Compose oficial del docente (externo); inspección visual del dashboard;
MA-8 (video/defensa). CA1 con volúmenes vacíos firmado 2026-12-04.
Tags `etapa1-v1.0` / `etapa2-v1.0` creados. Suite `etapa2-test` 2026-12-04:
131 OK (+ DAG real + CA2 + SCD2 OLTP + R3 scheduler). La conciliación
(`verificar --warehouse`) ya lee `analitica.*` y falla sin tablas ni oráculo;
Thrift se pausa en publicar+registrar (B-02); el reproceso `--lote` reutiliza
el lote completo en vez de borrarlo. Kill -9 del publicador, SCD2 desde el
OLTP y R3 (scheduler crea `scheduled__*` + `try_number>=2`) están en código.
El cambio de especialidad ya tiene endpoint (`PATCH /profesionales/:id` con
`especialidadId`) y prueba de integración en `catalog_integration_test.go`; la
prueba SCD2 del pipeline aún muta la BD directamente, pero el endpoint ya está
cubierto por el catálogo. Quedan video MA-8 e inspección visual de Superset
(humanos).

### Decisiones de diseño (cerradas)

Detalle y ejemplos en [`docs/etapa2/contratos.md`](../etapa2/contratos.md).

| Decisión | Cerrada como |
|----------|--------------|
| Versión por cita en el OLTP | `version bigint` en `"Cita"`, +1 dentro de `app."prepararCita"` en la misma transacción (mig. 08) |
| Corte incremental | Candado `SHARE` sobre `"Cita"`, `clock_timestamp()` como tope, cursor `(actualizadoEn, id)` por keyset; punto de control aparte del estado de aplicación |
| Publicación de particiones | Hecho por mes de `inicio`; reescritura en staging y registro de publicación (CR-7) |
| Estrella E0-3 | Diseño cerrado en `contratos.md`; CR-3…CR-5 conforman dimensiones, historia y hechos en DataFrames, sin publicación ni DDL |

Respaldo de la propuesta de corte: `TestE2_2_ConfirmacionTardiaQuedaPorDebajoDelMaximo`.

### Requisitos (prueba esperada → estado)

| Req. | Qué | Prueba que lo demuestra | Estado |
|------|-----|-------------------------|--------|
| E2-1 | Esquema de extracción y versión por cita | `TestE2_1_*` (fuente y versión hechas) | hecho (versión mig. 08, esquema E0-1, EL cerrado 7/7) |
| E2-2 | Incremental con punto de control | Corte con empates y confirmación tardía | hecho (corte, desempate y punto de control probados) |
| E2-3 | Lotes crudos con manifiesto | Archivo incompleto no cuenta como lote | hecho (manifiesto, dedup entre ejecuciones y publicación en las corridas I-2) |
| E2-4 | Carga histórica e incremental sin huecos | `test_E2_4_historica_mas_incremental_sin_huecos_ni_duplicados` con dos lotes reales del extractor | hecho (preparado y publicación visible en las corridas I-2) |
| E2-5 | PySpark, validación, dedup, cuarentena | `test_E2_5_*` contra `etapa2/control/esperado.json` | hecho (CR-1…CR-7 + corrida Airflow real) |
| E2-6 | DAG de Airflow | Falla propaga, reproceso por parámetro | hecho: corrida completa + CA2 + schedule/retry R3 (`test_E2_6_corrida_programada_reintenta_tras_falla`) |
| E2-7 | Estrella en Parquet y Metastore | Consulta por nombre en sesión nueva; `test_E2_7_claves_estables_entre_reconstrucciones`, `test_SCD2_*`, `test_E2_8_*` y `test_E2_7_catalogo_compartido_tras_reiniciar` | hecho: hechos publicados por CR registrados en el Metastore compartido (ubicación `/data/warehouse/<tabla>`) |
| E2-8 | Idempotencia y publicación por partición | Lote repetido; corte a mitad de publicar; hechos y particiones en `test_transformacion.py` y `test_publicacion.py` | hecho (CR-5…CR-7 + CA2); `estado_publicacion` + pausa de Thrift (B-02/MA-D17); kill -9 real en `test_E2_8_kill9_*` |
| E2-9 | Cuatro indicadores y dashboard | Esperados del control; inspección visual | hecho sobre hechos del pipeline (`test_E2_9_*`); inspección visual **no verificada** |
| E2-10 | Aislamiento por clínica en Superset | Cuenta de clínica no ve otra, ni con parámetros ni en caché | hecho (`test_E2_10_*`; caché apagada) |
| E2-11 | `docker compose up --build -d` único | Instalación limpia y reinicio | hecho (CA1 firmado 2026-12-04 con volúmenes `mc_ca1_*` vacíos; job `spark` en perfil `etl`) |
| E2-12 | Optimización medida | ≥3 corridas por variante, mismo resultado | hecho: `scripts/etapa2-bench.sh`, 5M hechos, 5 corridas, 448→169 ms; [`informe.md`](../etapa2/rendimiento/informe.md) |
| SCD2 (R7) | Profesional con historia | Cinco `test_SCD2_*`, asociación CR-5 y `test_E2_5_scd2_desde_el_oltp` (cambio real en OLTP → DAG → dos versiones) | hecho (control + evidencia extractor→SCD2→hecho desde el OLTP) |

**E2-6 — cerrado (I-2, 2026-12-03):** corrida completa verificada en dos modos
y CA2 recorrido por la API; `validar` = `publicar --dry-run` confirmado en
código; `params.hasta` retirado (decisión D5). Detalle en
[`docs/etapa2/pipeline/airflow.md`](../etapa2/pipeline/airflow.md).

Ya existe: `etapa2/control/` (datos y esperados), `etapa2/tests/test_control.py`
(oráculo, 20 pruebas) y `origen_etl_integration_test.go` (`TestE2_1_*`,
`TestE2_2_*`, `TestE2_8_*`).

### Aceptación (CA1–CA8)

CA1 instalación y persistencia (checklist firmado en `docs/etapa2/guia.md`) · CA2 API → pipeline
y reprogramación (`test_CA2_recorrido_api_a_warehouse`) · CA3 duplicados y lote repetido ·
CA4 cortes en extracción, tarea y publicación · CA5 cuarentena y versión atrasada ·
CA6 indicadores contra el control (hechos del pipeline, `test_E2_6_corrida_completa_*`) ·
CA7 aislamiento (pruebas `test_E2_10_*`) · CA8 regresiones de Etapa 1 y optimización.
CA3/CA4/CA5 con evidencia de funciones y de corrida integrada; CA8 (Etapa 1) en
verde vía gate/smoke con la pila OLAP arriba (EL-6) y benchmark E2-12 hecho.

## 6. Trade-offs conscientes y pendientes menores

- Globals `Set*Store` a nivel de paquete: se mantienen para pruebas de handler ligeras sin cablear el router completo.
- `directAccessGrantsEnabled: true` en el realm de desarrollo: necesario para CLI, smoke y `.http` (no es el modelo de producción).
- Sin prueba unitaria dedicada de `permisos.RolDesdeCodigoBD`/`CanCodigoBD`; los cubren las pruebas RF17 de integración y de handler.
- `docs/PY-Etapa2-OLAP.pdf` queda fuera del control de versiones.
- Subagente `medicitas-hard` fijado en `grok-4.7-medium`; no se comprobó que el modelo se aplique.

## 7. Para el próximo chat

1. Leer `AGENTS.md`, `LESSONS.md`, este archivo y `FEATURES.md`; correr `git status` y `git log --oneline -15`.
2. Siguiente trabajo útil: MA-8 (video/defensa), inspección visual del dashboard y Compose del docente cuando llegue.
3. Gate antes de cada commit: `./scripts/gate.sh`.

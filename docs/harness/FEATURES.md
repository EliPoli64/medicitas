# Features

Qué existe hoy y con qué prueba se demuestra. Se actualiza cuando cambia el
comportamiento; la bitácora de abajo es el historial. Presupuesto: ~100 líneas.

## Etapa 1 (OLTP, entregada)

- API Go por módulos de dominio, PostgreSQL con RLS, Keycloak, Redis. RF1–RF21 e I1–I8
  con trazabilidad en [`docs/etapa1/informe-pruebas.md`](../etapa1/informe-pruebas.md).
- Contratos en `docs/etapa1/api/`, OpenAPI en `api/openapi/openapi.yaml`, diccionario en
  `docs/etapa1/diccionario-datos.md`, diagramas en `docs/etapa1/diagramas/`.
- RF17 y ownership «solo propio»: matriz en `permisos` ∩ roles del JWT ∩ `Usuario.rolCodigo`
  (I5: clínica desde BD, no del token).
- RF4: `PATCH /profesionales/:id` acepta `especialidadId`; limpia los servicios
  incompatibles y las citas ya creadas conservan su servicio histórico (SCD2).
- JWT: `azp`/`aud` = `KC_CLIENT_ID`; JWKS en caché expira y falla cerrado si el refresh falla.
- RF1/RF2: service account `api-admin` (`client_credentials`, solo `manage-users` +
  `view-realm` en `realm-management`); cliente OIDC `api` con URIs explícitas (sin `*` en
  redirect/webOrigins). `GIN_MODE=release` y healthcheck de `/health` en Compose.
- Migración 06: `reprogramada` exige cita hija; `search_path` en tres triggers.
- Migración 07: I3 con advisory lock `(clinicaId, profesionalId)`; acortar `HorarioAtencion`
  revalida citas `reservada` futuras; `Bloqueo` con `EXCLUDE USING gist` (`23P01` → 409);
  `GRANT EXECUTE` función por función en `app`; drop `AgendaVersionProfesionalIdx`.
- HTTP: timeouts, cuerpo ≤ 1 MiB, 500 sin fugas. Postgres/Redis en `127.0.0.1`; API non-root.
- Convención 7: cero imports dominio→dominio fuera de `identidad`/`permisos`; primitivos en
  `platform/audit` y `platform/availabilitycache`; `httpx.BindJSON` compartido;
  `disponibilidad` y `pacientes` particionados; `gofmt` limpio en `api/cmd` y `api/internal`.

## Etapa 2 (OLAP, en curso)

- **Versión por cita** (migración 08): `"Cita"."version"` nace en 1 y sube en cada
  `UPDATE` dentro de `app."prepararCita"`; la cita hija de una reprogramación empieza en 1.
  Índice `(actualizadoEn, id)` para el corte. Pruebas `TestE2_1_*`.
- **Cuenta de extracción** (migraciones 09 y 10): `medicitas_etl` NOLOGIN (la clave la pone el
  arranque), `SELECT` solo en citas y dimensiones, `MAINTAIN` solo en `"Cita"` para el
  `LOCK SHARE` del corte (PostgreSQL 18), `BYPASSRLS` justificado; sin `INSERT`/`UPDATE`/`DELETE` y sin acceso a
  pacientes, notas ni usuarios. Prueba `TestE2_10_RolEtlLeeSoloLoAnalitico`.
- **Extractor por lotes** (`etapa2/jobs/`): esquema explícito sin PII, candado `SHARE` +
  `clock_timestamp`, ventana por keyset `(actualizadoEn, id)`, lote con manifiesto atómico,
  punto de control que solo avanza tras verificar. CLI `--lote auto`, `--desde` y `--hasta`
  (acotado al reloj de la base), nombres de lote validados. Pruebas `test_extraccion.py`.
- Contratos E0 en [`docs/etapa2/contratos.md`](../etapa2/contratos.md); reparto por frentes
  en [`docs/etapa2/plan-trabajo.md`](../etapa2/plan-trabajo.md).
- DAG `etl_medicitas` (MA-6): cadena CLI E0-4 en `etapa2/airflow/dags/`; prueba estructural
  `etapa2/tests/test_dag.py`; servicio **Airflow real** en Compose (2.10.4, SequentialExecutor +
  SQLite, `:8081`); tarea `extraer` probada en runtime (`airflow tasks test`, **1597 leídas**).
  Narrativa en [`docs/etapa2/pipeline/airflow.md`](../etapa2/pipeline/airflow.md).
- MA-2 (detalle): servicio `superset` (`apache/superset:4.1.4`) en Compose, bootstrap al arrancar
  y conexión `analitica` contra Thrift.
- MA-5: dashboard `indicadores` creado por `etapa2/superset/crear_dashboard.py`
  (datasets Hive `analitica`, cuatro gráficos, última carga, filtros clínica/año/mes).
- MA-7: roles `clinica_norte` / `sur` / `este` con RLS `clinica_id='…'`
  (`etapa2/superset/aplicar_rls.py`). Caché de Superset sigue apagada.
  Narrativa en [`docs/etapa2/superset/seguridad.md`](../etapa2/superset/seguridad.md).

## Harness y ecosistema de trabajo

- `AGENTS.md`, subagentes `.cursor/agents/`, skills en `skills/` (Windows: `link-skills.ps1`).
- `scripts/gate.sh`: vet, unitarias, integración si la pila está arriba, Etapa 2.
- `e2e-smoke.sh`: portable; 125/125 en Git Bash Windows (`--data-binary @$archivo`, `jq --rawfile`).
- `httpapi/arquitectura_test.go`: convención de imports sin excepciones.

## Etapa 2 (OLAP): lo hecho

- Control `etapa2/control/` y oráculo en `etapa2/tests/` (E2-5, E2-8, E2-9, SCD2).
- OLTP como fuente: 4 integraciones E2-1/E2-2/E2-8 (`origen_etl_integration_test.go`).
- Plan de reparto: [`docs/etapa2/plan-trabajo.md`](../etapa2/plan-trabajo.md) (frente C = Matías).
- MA-1: vols `mc_raw`/`mc_warehouse`/`mc_metastore`/`mc_superset`, `etl-init`,
  metastore, `spark-thrift`, `airflow` y `superset` en un solo `docker compose up --build -d`.
  Flujo: `scripts/etapa2-up.*` → carga inicial/DAG → `scripts/etapa2-test.*` (`E2_INFRA=1`).
  `publicar_fixture` queda como ayuda de pruebas y exige `E2_SOLO_PRUEBAS=1`/`E2_INFRA=1`.
  El job `spark` de extracción sigue en el perfil `etl`.
- MA-2/MA-5/MA-7 (primero sobre **fixture provisional** `analitica.*`, hoy sobre hechos del
  pipeline): Superset 4.1.4, dashboard `indicadores`, RLS por clínica (caché apagada). Matriz:
  [`docs/etapa2/matriz-requisito-prueba.md`](../etapa2/matriz-requisito-prueba.md).
- Integración I-1…I-4: hechos de CR en el Metastore compartido, DAG completo en
  dos modos, dashboard/RLS revalidados sin tocar datasets y CA2 por la API.
  Decisiones y trade-offs: [`docs/etapa2/decisiones.md`](../etapa2/decisiones.md).
- MA-3/MA-4: SQL `jobs/indicadores/consultas/{a,b,c,d}.sql` + `verificar.py` +
  `test_indicadores.py`. Verificación Spark: `./scripts/etapa2-test.sh` (en el host
  Windows los tests siguen en skip a propósito).
- CR-1/CR-2: validación E0-1 de nombres y tipos, referencias y cuarentena;
  motivos `cita_invalida`/`version_invalida`; dedup exacto y por
  `(clinica_id, cita_id)`, última versión y descarte idempotente de las ya
  publicadas. Contenidos contradictorios para una misma versión lanzan
  `ConflictoVersion`. E2-5/CA3/CA5 parciales hasta orquestar y publicar.
- CR-3: claves tenant estables, clínica/servicio desde snapshots y calendario
  2024–2027 en `dimensiones.py`.
- CR-4: historia SCD2 de especialidad, SK por versión, vigencias sin solape y
  asociación de citas por `creado_en` en `scd2.py`; snapshots nulos o
  contradictorios se rechazan. E2-7/R7 parciales hasta publicación y catálogo.
- CR-5: `particiones.py` integra el hecho E0-3 con clínica, servicio y profesional
  SCD2, fechas/anticipación en America/Costa_Rica y particiones origen+destino;
  `test_transformacion.py` (13 tests en Docker). E2-7/E2-8 se completaron con la
  publicación y el catálogo de CR-7/CR-8 (abajo); no hay estrella sin publicar.
- CR-6: `procesar.py` verifica manifiesto, fuentes, conteos y esquema E0-1; aplica
  el mismo camino a carga histórica (`corteDesde=null`) e incremental; conserva
  la historia SCD2 en `historial_profesionales`; escribe solo hechos por aplicar
  y dimensiones completas en `preparados/<loteId>` por temporal+rename, con CLI
  E0-4. `test_procesar.py` usa dos lotes escritos por el extractor real y prueba
  conciliación, repetición y conservación de claves. E2-4/E2-5 parciales hasta
  publicación; no se afirma el pipeline de punta a punta.
- CR-7: `publicar.py` publica por partición con staging validado, aviso
  `publicacion.pendiente.json`, diario `publicacion.jsonl`, respaldo/rename
  recuperable, `generacion.json`, `lotes_aplicados.jsonl` y `ultima_carga`;
  `--dry-run` valida sin mutar. `test_publicacion.py` (4 tests en Docker) cubre
  idempotencia, filas ajenas, cambio de partición, corte a mitad, bloqueo de
  lectores, reintento y CLI; los lotes ya aplicados son no-op y los respaldos de
  particiones se recuperan antes de staging. E2-8/CA4 parciales hasta Airflow real.
- CR-8: `ddl/01_metastore.sql` y `02_particiones.sql` declaran seis tablas
  `EXTERNAL ... STORED AS PARQUET`; `jobs/catalogo/registrar.py` aplica el DDL,
  sincroniza particiones con `MSCK ... SYNC` o `ADD`/`DROP IF EXISTS`, usa
  `HIVE_METASTORE_URI` o un Derby embebido y expone CLI E0-4. `test_catalogo.py`
  (2 tests) publica dos lotes, consulta por nombre y reinicia la sesión.
  E2-7/CA1 parciales hasta Metastore compartido y Superset (MA-1/MA-2).
- EL-5: `scripts/etapa2-datos.sh` ejecuta el seed de forma idempotente y
  comprueba que hay ≥3 clínicas, ≥3 especialidades, ≥2 meses con citas y
  pacientes/contactos sintéticos (`PAC-*`, `@example.*`). El extractor no lee
  `Paciente`/`ContactoPaciente`; el contrato E0-1 lo prueba `test_extraccion.py`.
- EL-7/E2-12: `scripts/etapa2-bench.sh` + `jobs/indicadores/benchmark.py`
  generan 5 000 000 de hechos sintéticos, comparan `a.sql` base contra la
  variante con poda de particiones, verifican que el resultado es idéntico y
  miden 5 corridas tras calentar. Informe y planes en
  [`docs/etapa2/rendimiento/informe.md`](../etapa2/rendimiento/informe.md).
- EL-6: regresión de Etapa 1 con la pila de Etapa 2 arriba: `gate.sh` (Go vet +
  unitarias + integración) y `e2e-smoke.sh` 125/125 el 2026-12-03; la suite Spark
  quedó en 96 OK y los 3 casos de socket se rerun con SELinux deshabilitado
  (ver [`TESTING.md`](TESTING.md)).

- Revisión externa 2026-12-03 (fixes): `verificar --warehouse` califica
  `analitica.*` y falla si no hay tablas; sin `--warehouse` ya no cae al
  oráculo (m-02); reproceso `--lote` reutiliza el lote; `registrar` corrige
  `LOCATION`; privilegios ETL por columna (migración 11); `estado_publicacion`
  + pausa de `spark-thrift` en publicar/registrar (B-02); fail-closed con
  claves `admin` salvo `PERMITIR_CLAVES_EJEMPLO=1` (I-05); PATCH de paciente
  atómico con bitácora (m-07); kill -9 real y SCD2 desde el OLTP; deadlock
  → 409; ADR MA-D17…D19. `gate.sh` marca NO DEMOSTRADO si omite
  integración/Spark.

## Bitácora

Una línea por feature terminada, la más nueva al final. Se llena en el mismo commit.

| Fecha | Feature | Requisitos | Pruebas | Commit |
|-------|---------|------------|---------|--------|
| 2026-11-28 | Gate, harness y subagentes | R9 | `./scripts/gate.sh` | 7ea9f7c |
| 2026-11-28 | Skills en el proyecto (Linux y Windows) | R9 | `link-skills.ps1` | bf3626b, 4d9eb3c, d1a2c1e |
| 2026-11-28 | Control Etapa 2 y oráculo | E2-5, E2-8, E2-9, SCD2 | `etapa2/tests` (20) | 6cf5dac |
| 2026-11-28 | Garantías OLTP como fuente | E2-1, E2-2, E2-8 | `TestE2_*` (4) | 6cf5dac |
| 2026-11-28 | Fixtures únicos (`fixtures.Sufijo`) | I1 | integración paralela | a008471 |
| 2026-11-28 | Timeouts HTTP, límite 1 MiB, 500 seguros | R9 | unitarias handlers | a50bcd8 |
| 2026-11-28 | Migración 06 reprogramación + triggers | I1, RF10 | `TestRF10_ReprogramadaSinCitaHijaSeRechaza` | 8c78189 |
| 2026-11-28 | Smoke portable y `--with-go` | R9 | `e2e-smoke.sh` | 46f71cc |
| 2026-11-28 | Bind 127.0.0.1 y API non-root | R9 | compose + integración | d1b399b |
| 2026-11-28 | Prueba arquitectura imports dominio | conv. 7 | `arquitectura_test.go` | 3bfa546 |
| 2026-11-28 | Smoke E2E 125/125 en Windows (UTF-8) | R9 | `e2e-smoke.sh` RF15 | d4827a9 |
| 2026-11-28 | RF17 ∩ `Usuario.rolCodigo` | RF17, I5 | unitarias permisos | 9c5b0e4, 2c84f07 |
| 2026-11-28 | JWT `azp`/`aud` y JWKS fail-closed | R9 | unitarias keycloak | f12a8d1 |
| 2026-11-28 | `api-admin`, cliente OIDC, release, health | RF1, R9 | compose + smoke | a330e38 |
| 2026-11-28 | Migración 07: I3, horario, bloqueo, EXECUTE | I1, I3, RF7 | integración postgres | 2238211 |
| 2026-11-28 | Imports 0 excepciones; BindJSON; partición | conv. 7 | `arquitectura_test.go` | 2c84f07 |
| 2026-11-28 | `gofmt` en `api/cmd` e `internal` | R9 | `gofmt -l` vacío | 2c84f07 |
| 2026-11-28 | Docs alineadas con el código; trazabilidad y ROADMAP con el estado completo | R9 | `informe-pruebas.md`, gate | (ver `git log`) |
| 2026-11-28 | Mig. 07 reaplicable (instalación limpia OK) | R9 | `TestMigraciones_05a07SeReaplicanSinError` | (ver `git log`) |
| 2026-12-01 | MA-1 lite: spark + vols + etl-init | E0-5, E2-11 | `etapa2-test` 56 OK (contenedor) | (ver `git log`) |
| 2026-12-02 | Airflow Compose + `extraer` real (1597) | E2-6, MA-6 | `airflow tasks test` + `etapa2-test` 64 OK | (docs; ver `git log`) |
| 2026-12-02 | Superset 4.1.4 + conexión `analitica` | E2-11, MA-2 | `test_E2_11_superset_bootstrap_idempotente_y_conectado` | (ver `git log`) |
| 2026-12-02 | Dashboard E2-9 sobre fixture `analitica` | E2-9, MA-5, CA6 | `test_E2_9_dashboard_*` | (ver `git log`) |
| 2026-12-02 | RLS por clínica en Superset | E2-10, MA-7, CA7 | `test_E2_10_*` | (ver `git log`) |
| 2026-12-02 | Cierre MA-1: scripts + CA1 `mc_ca1` | E2-11, CA1, MA-8 | `etapa2-test` 76 OK + checklist README | (U7) |
| 2026-12-02 | CR-1: validación y cuarentena PySpark | E2-5, CA5 | `etapa2-test` 66 OK; gate en contenedor Go | (este commit) |
| 2026-12-02 | CR-2: dedup y versiones entre ejecuciones | E2-3, E2-5, CA3, CA5 | suite Spark 68 OK (contenedor, 0 skips) | (este commit) |
| 2026-12-02 | CR-3: dimensiones conformadas y calendario | E2-7 (parcial) | suite Spark 69 OK (contenedor, 0 skips); gate en contenedor Go | (este commit) |
| 2026-12-02 | CR-4: profesional SCD2 y asociación histórica | E2-7, R7 (parciales) | suite Spark 73 OK (contenedor, 0 skips); gate en contenedor Go | (este commit) |
| 2026-12-02 | CR-5: hecho integrado y guardas de calidad | E2-7, E2-8 (parciales) | suite Spark 77 OK (contenedor, 0 skips); gate en contenedor Go | (este commit) |
| 2026-12-02 | CR-6: carga histórica e incremental preparada | E2-4, E2-5 (parciales) | `test_procesar.py` 3 OK; suite Spark 80 OK (contenedor, 0 skips); gate en contenedor Go | (este commit) |
| 2026-12-02 | CR-7: publicación recuperable por partición | E2-8, CA4 (parciales) | `test_publicacion.py` 4 OK; suite Spark 84 OK (contenedor, 0 skips); gate en contenedor Go | (este commit) |
| 2026-12-02 | CR-8: DDL y catálogo Hive | E2-7, CA1 (parciales) | `test_catalogo.py` 2 OK; suite Spark 86 OK (contenedor, 0 skips); gate en contenedor Go | (este commit) |
| 2026-12-02 | Correcciones CR-5…CR-8: recuperación, no-op y sincronización | E2-4, E2-7, E2-8 (parciales) | 4 pruebas focalizadas OK; suite Spark 87 OK (contenedor, 0 skips); gate en contenedor Go | (este commit) |
| 2026-12-03 | EL-5: datos sintéticos verificados | E2-10, §4 | `scripts/etapa2-datos.sh` (3 clínicas, 4 periodos, 12 PAC-*) | (este commit) |
| 2026-12-03 | EL-7/E2-12: poda de particiones medida | E2-12 | `scripts/etapa2-bench.sh`, 5M hechos, 5 corridas, 448→169 ms | (este commit) |
| 2026-12-03 | EL-6: regresión con la pila OLAP arriba | CA8 | gate Go (vet+unit+integración) + smoke 125/125 + suite Spark 96 OK | (este commit) |
| 2026-12-03 | E0-4/E2-2: `--hasta` y `--lote auto` en el extractor | E2-2, E2-3 | `test_extraccion` 38 OK + extracción real de 269 citas con manifiesto | (este commit) |
| 2026-12-03 | Revisión externa: conciliación real, barrera de publicación y seguridad | E2-8, E2-9, E2-10, CA4, CA6 | `test_E2_9_warehouse_*`, `test_E2_8_publicacion_interrumpida_*`, privilegios por columna, `test_dag`, gate | (este commit) |
| 2026-12-04 | Cierre revisión: B-02 Thrift, I-05 claves, m-02/m-07, kill-9, SCD2 OLTP, ADR | E2-8, E2-10, CA4, SCD2 | `lectura_externa`, `ClavesEjemploRechazadas`, `TestM07_*`, `test_E2_8_kill9_*`, `test_E2_5_scd2_*` | `37438d2`+docs |
| 2026-12-04 | R3 Airflow: scheduler crea `scheduled__*` + retry (`try_number>=2`) | E2-6, R3 | `test_E2_6_corrida_programada_reintenta_tras_falla`, MA-D20 | `2f7c0a0`, `f3c5e49` |
| 2026-12-04 | RF4: cambio de especialidad por `PATCH /profesionales/:id` | RF4, SCD2 | `TestUpdateProfesionalEspecialidad`, `TestUpdateProfesionalSinCampos400`, `TestIntegrationRF2aRF4Catalogo` | (este commit) |

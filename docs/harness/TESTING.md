# Testing

## Gate

```bash
./scripts/gate.sh                    # go vet + unitarias + integración + Etapa 2
./scripts/gate.sh --sin-integracion  # parcial explícito (marca NO DEMOSTRADO)
./scripts/gate.sh --sin-etapa2       # parcial explícito (marca NO DEMOSTRADO)
```

Corre en Linux, macOS, WSL y Git Bash. La integración se omite, avisando, si la
API no responde en `API_BASE`. Antes de cada commit: todo en verde.

## Qué probar y cómo

- **Bug:** primero la prueba que falla por la razón reportada; verla roja; luego el arreglo.
- **Unitarias de la API** (`api/internal/<dominio>/*_test.go`): handlers con stores falsos
  (`testsupport`). Sin Docker.
- **Integración** (`//go:build integration`): contra Postgres, Redis y Keycloak reales. Datos con
  `testsupport/fixtures`; cada prueba crea su propia clínica.
- **Fuente de la extracción** (`platform/postgres/origen_etl_integration_test.go`): garantías del
  OLTP que el pipeline necesita (marca de tiempo, reprogramación, empates, sin borrado) y la
  versión por cita de la migración 08 (`TestE2_1_*`) y el rol de extracción (`TestE2_10_*`).
- **Control de Etapa 2** (`etapa2/tests/`, `unittest` de la biblioteca estándar): datos fijos,
  esperados hechos a mano y un oráculo en Python puro. Sin dependencias. `test_extraccion.py`
  cubre corte, manifiesto y punto de control sin Spark; su caso `ExtraccionReal` (con
  `E2_INFRA=1`) ejecuta una extracción real contra el OLTP y verifica manifiesto y checkpoint.
  El gate del host solo exige este bloque; no demuestra el pipeline Spark. Si las pruebas Spark
  se omiten sin `--sin-etapa2`, el gate termina con `GATE: NO DEMOSTRADO` y código distinto de 0.
- **Pipeline PySpark** (en Docker, no en el host): lógica en funciones puras sobre DataFrames;
  sesión Spark del servicio Compose (Linux). Casos de bajo costo y alto riesgo: ventana y empates
  del corte, orden por versión, deduplicación entre corridas, reescritura de una partición, las
  cuatro fórmulas con denominador nulo, SCD2 sin solapes. `test_procesar.py` escribe dos lotes
  con `jobs.extraccion.lote.escribir_lote` (histórico e incremental), no con JSON a mano, y
  comprueba preparado, cuarentena, repetición e historia entre ejecuciones; un fixture de hechos
  visibles ejercita dedup y **no** demuestra publicación CR-7. `test_publicacion.py`
  publica dos lotes reales, concilia los cuatro indicadores contra el oráculo y
  prueba idempotencia, filas ajenas, cambio de partición, corte a mitad con
  respaldo, bloqueo de lectores, reintento y `--dry-run`; repetir un lote aplicado
  no cambia `ultima_carga` ni el diario. `test_procesar.py` también simula cortes
  entre rename de historia SCD2 y preparado. No sustituye una corrida real de
  Airflow. `test_catalogo.py` aplica el DDL, consulta por nombre en una segunda
  sesión con Derby embebido y sincroniza particiones borradas físicamente con
  `DROP`/`SYNC`; no simula el Metastore compartido.
  Correr con
  `./scripts/etapa2-test.sh` (o el equivalente Compose). Un `skip` en Windows **no** cierra
  E2-5/E2-9.
- **Datos sintéticos y optimización** (EL-5, E2-12): `./scripts/etapa2-datos.sh` ejecuta el
  seed y falla si no hay ≥3 clínicas, ≥3 especialidades, ≥2 meses con citas o datos
  sintéticos (`PAC-*`, `@example.*`). `./scripts/etapa2-bench.sh --filas 5000000
  --repeticiones 5 --regenerar` mide la consulta `a.sql` contra su variante con poda de
  particiones, exige el mismo resultado y deja la tabla y los planes en
  `docs/etapa2/rendimiento/{mediciones.md,planes.txt}`. El informe es
  [`docs/etapa2/rendimiento/informe.md`](../etapa2/rendimiento/informe.md); se corre en el contenedor
  `spark`, no en el host.
- **Infra Etapa 2 con pila** (`E2_INFRA=1`, solo vía `scripts/etapa2-test.*` tras
  `etapa2-up` o con la pila ya arriba):
  - `test_infraestructura.py`: metastore persistente (E2-11), Thrift por nombre (E2-7),
    Superset bootstrap y conexión Thrift (E2-11).
  - `test_superset_dashboard.py`: estructura del dashboard (host) y datos vs control sobre
    hechos del pipeline (E2-9; la fixture queda para su propia prueba).
  - `test_aislamiento.py`: seis casos E2-10 / CA7 (RLS, parámetros, caché apagada).
  - `test_indicadores.test_E2_7_fixture_en_metastore_en_sesion_nueva`: catálogo `analitica.*`.
  - Etapas finales del script (banderas aparte): `E2_DAG_REAL=1` (DAG OLTP),
    `E2_CA2=1` (CA2 + SCD2 OLTP), `E2_AIRFLOW_R3=1` (scheduler `scheduled__*` +
    retry; MA-D20).
  El gate del host (`unittest` sin Docker) **no** ejecuta estos casos; cuenta solo el oráculo
  y extracción sin Spark.
- **Regresión con la pila de Etapa 2 (EL-6, 2026-12-03):** `./scripts/gate.sh` (Go vet +
  unitarias + integración) y `./scripts/e2e-smoke.sh` (125/125) con el OLTP y los servicios
  de Etapa 2 arriba. La suite Spark reportó 96 pruebas OK; los 3 casos de
  `test_infraestructura` que usan `/var/run/docker.sock` fallan en Fedora con SELinux
  (`PermissionError`) y se rerun con `--security-opt label=disable`, el GID del socket y
  `-u 0:<gid>`: 3 OK. En Windows/Git Bash no aplica.
- **Regla del esperado:** el resultado esperado nunca sale del mismo cálculo que se evalúa. Los
  esperados viven en `etapa2/control/esperado.json`.
- Una prueba nueva se nombra con su requisito: `TestE2_8_...`, `test_E2_9_b_...`, `TestIntegrationRF9...`.
- Identificadores únicos en integración: `testsupport/fixtures.Sufijo()` (no el reloj).
- Imports entre dominios: `api/internal/httpapi/arquitectura_test.go` exige la convención 7 con
  **cero** excepciones (solo `platform`, `identidad` y `permisos` entre paquetes de dominio).
- Invariantes del motor: integración en `api/internal/platform/postgres` (`reprogramacion_integration_test.go`,
  `concurrencia_bd_integration_test.go`, p. ej. I3 y `TestRF10_ReprogramadaSinCitaHijaSeRechaza`).

## Comprobar que una prueba sirve

Muta el código (o la copia del oráculo) y mira que la prueba falle. Las 20 pruebas del control
se verificaron así: contar `reprogramada` en el denominador de cancelación, o dejar que una
versión atrasada reemplace, rompe 2 y 7 pruebas respectivamente.

## Variables de las pruebas de integración

`DB_HOST`, `DB_PORT` (por defecto **5432**; debe igualar `POSTGRES_PORT` en tu `.env`),
`DB_USER`, `DB_PASSWORD`, `DB_NAME`, `REDIS_ADDR`, `API_BASE`, `KC_TOKEN_URL`.
`scripts/gate.sh` y `scripts/e2e-smoke.sh` leen `DB_PORT` desde `.env`. Detalle en
SETUP.md §7 y `skills/pruebas`.

## Lo que las pruebas no muestran

Inspección **visual** del tablero Superset (filtros, layout, gráficos a ojo), caché
rehabilitada en producción y rendimiento en el Compose del docente u otro hardware
(E2-12 se midió en Docker local; ver [`informe.md`](../etapa2/rendimiento/informe.md)).
Se reportan como "no verificado".

## Trampas de herramientas (Windows)

- Smoke en Git Bash: una comprobación RF15 (tilde) falla por `jq.exe` (ver LESSONS 2026-11-28).
- Escribir archivos con `Set-Content`/`Out-File` mete BOM o CRLF; normaliza a UTF-8 sin BOM y LF.
- Si otro Postgres ocupa 5432 en el host, cambia `POSTGRES_PORT` en `.env` y alinea `DB_PORT`.
- No instalar JDK/Hadoop/winutils/PySpark en el host para Etapa 2: el runtime es Docker
  (LESSONS 2026-12-01). `derby.log` / `metastore_db/` en la raíz son residuos de una sesión local.
- En **PowerShell**, `./scripts/etapa2-*.sh` no ejecuta Bash: Windows abre el `.sh` en el
  editor. Usar `.\scripts\etapa2-up.ps1` / `etapa2-test.ps1`, o Git Bash con los `.sh`.
- **Fedora/SELinux:** los 3 tests de `test_infraestructura` que abren
  `/var/run/docker.sock` fallan con `PermissionError` dentro del contenedor `spark`. Para
  rerun: `docker run --security-opt label=disable --group-add "$(stat -c %g /var/run/docker.sock)" -u "0:$(stat -c %g /var/run/docker.sock)" ...` con la red y volúmenes
  de Compose. El resto de la suite no usa el socket.

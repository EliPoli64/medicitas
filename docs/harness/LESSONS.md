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
Arreglo: el original vive en `docs/etapa1/enunciado.md` y los enlaces apuntan ahí.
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

## 2026-12-01 — Spark/PySpark no se instala en el host
Síntoma: en Windows `test_indicadores.py` hacía skip por falta de `HADOOP_HOME`/winutils; se planteó instalar JDK 17 + winutils + pyspark local.
Causa: la Etapa 2 (como la 1) debe correr con `docker compose up`; el host Windows no es el runtime del pipeline (spec E2-11, MA-1).
Arreglo: Compose con Spark/Metastore/Thrift/Superset; las pruebas PySpark se ejecutan **dentro** del contenedor (Linux). Sin winutils en el host.
Guard: no documentar ni pedir Java/Hadoop/PySpark en el host; `scripts/etapa2-*.sh` y el gate usan el servicio Compose.

## 2026-12-01 — Gate verde con skip no demuestra el requisito
Síntoma: `unittest` pasó y el gate quedó OK, pero los 4 `test_E2_9_*` estaban omitidos.
Causa: `skipUnless` por runtime ausente cuenta como éxito del discover; el agente reportó “verde” como si E2-9 estuviera verificado.
Arreglo: distinguir “control (oráculo, sin Spark)” de “pipeline Spark en contenedor”. Un skip de Spark no cierra MA-3/MA-4.
Guard: reportar skips explícitos; no marcar E2-9 hecho hasta correr los tests en el servicio Docker.

## 2026-12-01 — No versionar `__pycache__` ni Derby local
Síntoma: el primer commit de indicadores metió `.pyc` y aparecieron `derby.log`/`metastore_db/` en la raíz.
Causa: correr PySpark en el host genera metastore embebido; `git add` sin filtro metió bytecode.
Arreglo: `.gitignore` con `__pycache__/`, `*.pyc`, `derby.log`, `metastore_db/`, `spark-warehouse/`.
Guard: commits con paths explícitos (skill `commit-work`); nunca `git add` de cachés de Spark.

## 2026-12-01 — `dim_profesional` duplicada multiplica hechos
Síntoma: en Docker, `test_E2_9_*` fallaba con conteos ~×2 en clinica-norte 2026-10.
Causa: el fixture copiaba `profesionales_lote2.csv` (p2 repetido) con el mismo `profesional_sk`; el JOIN del SQL duplicaba filas.
Arreglo: una fila por `(clinica_id, profesional_id)` en `fixture.filas_dim_profesional`.
Guard: el desglose por profesional no puede asumir unicidad del CSV de control.

## 2026-12-01 — PowerShell abre `.sh` en el editor
Síntoma: `./scripts/etapa2-up.sh` en PowerShell abre Cursor/VS Code y vuelca logs; Docker no arranca.
Causa: en Windows `.sh` no está asociado a Bash; el shell lo trata como archivo a abrir.
Arreglo: wrappers `scripts/etapa2-up.ps1` y `etapa2-test.ps1`; en Git Bash siguen valiendo los `.sh`.
Guard: documentar ambos en `docs/etapa2/guia.md`; no indicar solo `./scripts/*.sh` para Windows.

## 2026-12-01 — `LOCK TABLE` en PG18 exige `MAINTAIN`
Síntoma: el extractor fallaba al tomar `LOCK TABLE ... IN SHARE MODE` con el rol `medicitas_etl`.
Causa: en PostgreSQL 18 `REFERENCES` sobre `"Cita"` no basta para `LOCK`; hace falta privilegio `MAINTAIN` en la tabla.
Arreglo: migración 10 otorga `MAINTAIN` solo en `"Cita"` sin abrir `INSERT`/`UPDATE`/`DELETE`.
Guard: `TestE2_10_RolEtlLeeSoloLoAnalitico`; probar extracción real contra la pila, no solo mocks.

## 2026-12-01 — JDBC con `Class.forName` no ve `spark.jars`
Síntoma: el driver PostgreSQL no cargaba en Spark aunque `spark.jars` listaba el JAR.
Causa: `Class.forName` por ruta directa no usa el classpath que arma `spark.jars` en el driver.
Arreglo: declarar el JAR en `spark.driver.extraClassPath` (y alinear la imagen del servicio `spark`).
Guard: smoke de extracción JDBC dentro del contenedor antes de dar por cerrado el arranque Spark.

## 2026-12-02 — El extractor nunca había corrido de verdad
Síntoma: los unittest del extractor pasaban; en Airflow `extraer` reventaba al abrir sesión JDBC.
Causa: `sesion()` recibía `None` o un SparkSession nunca creado en el runtime del DAG (solo se probó lógica aislada).
Arreglo: cablear sesión real en el operador y validar con `airflow tasks test`.
Guard: además de `test_extraccion.py`, correr `docker compose --profile etl run --rm airflow airflow tasks test etl_medicitas extraer <fecha>`.

## 2026-12-02 — El fixture de clínicas no cuadraba con el oráculo
Síntoma: la conciliación de indicadores devolvía todos los conteos en cero tras publicar.
Causa: `_clinicas_control()` usaba `identificador` "CN"/"CS"/"CE", pero el oráculo y el seed usan el slug (`clinica-norte`).
Arreglo: el fixture usa el mismo `identificador` que el seed; la consulta filtra por `dim_clinica.identificador`.
Guard: cualquier fixture que alimente indicadores debe conservar los valores del seed, no inventar códigos.

## 2026-12-02 — Derby no crea una base sobre un directorio existente
Síntoma: `enableHiveSupport()` fallaba con `XJ041` al abrir el metastore embebido.
Causa: la sesión creaba con `mkdir` el directorio que Derby usa como base de datos.
Arreglo: crear solo el padre y dejar que Derby cree el directorio; `ETL_METASTORE_DIR` queda documentado.
Guard: no hacer `mkdir` del directorio de la base Derby; en producción usar el Metastore compartido.

## 2026-12-03 — Delegar todo a subagentes (pstack) dispara el costo
Síntoma: el bloque MA-1 se cerró bien, pero con gasto de tokens desproporcionado: 7 subagentes, cada uno releyendo AGENTS/skills y corriendo gate + suite en contenedor por unidad.
Causa: se delegó también lo mecánico (1–2 archivos, sin riesgo) y cada corrida completa de `etapa2-test` tarda ~12 min y escupe cientos de líneas; el coordinador además repitió contexto en cada briefing.
Arreglo: pstack/subagente **solo si** la unidad es difícil de verdad (compatibilidad de versiones, RLS/seguridad, concurrencia, un bug raro) o tiene >2 pasos con archivos disjuntos. Lo mecánico lo hace el chat principal con lectura estrecha (`rg -n`, rangos).
Guard: antes de delegar, responder en una línea «¿esto necesita pstack? sí/no y por qué criterio». Iterar con la **prueba única nombrada** (`-k test_E2_…` o el archivo), no la suite; gate + `etapa2-test` completos **una vez al cierre del bloque**, con salida a archivo y solo el `tail` a la vista. Reportes de subagente ≤10 líneas, sin logs pegados.

## 2026-12-03 — El DAG cargaba y `extraer` corría, pero la cadena nunca había corrido
Síntoma: al disparar `etl_medicitas` completo, `transformar` fallaba siempre; la corrida programada llevaba días en ese estado sin que nadie lo notara.
Causa: cuatro fallos apilados, ninguno visible sin corrida real: (1) Airflow crea los DAG en pausa y el arranque no despausaba; (2) el XCom de `extraer` traía la barra de progreso de Spark pegada al JSON (stdout E0-4 sucio) y las comillas dobles del JSON, sustituidas por Jinja dentro de `"…"`, cortaban el argumento `--lote`; (3) el DAG pasaba `--lote auto` literal: id fijo que `publicar` aplica una sola vez; (4) el lote nacía con `duracion_minutos int` (JDBC) contra el `bigint` de E0-1.
Arreglo: despausar en el arranque + healthcheck de airflow; `spark.ui.showConsoleProgress=false` en `jobs/comun/spark.py`; JSON de XCom entre comillas simples; sin `--lote` si no hay `params.lote` (el extractor genera el id del corte); `lote.escribir_lote` ajusta cada DataFrame a `esquema.schema_spark` antes de escribir.
Guard: `test_E2_6_corrida_dag_real_lote_oltp` y `test_E2_6_corrida_completa_concilia_y_publica`; un DAG que solo "carga sin errores" no está probado.

## 2026-12-03 — El smoke deja residuos que parecen datos de la demo
Síntoma: EL-5 falló con 287 pacientes ajenos a `PAC-*` y 12 contactos `@example.com` en el OLTP.
Causa: `e2e-smoke` e integración crean clínicas/pacientes de prueba (`id-*`, `DISPO-*`, `RF9-*`) en el mismo volumen; la semilla `demo-v1` ya estaba aplicada y no se reejecuta.
Arreglo: la comprobación cuenta los datos que aporta la semilla (`PAC-*`, `@example.*`), no exige que toda la base esté limpia; el ETL nunca lee `Paciente`/`ContactoPaciente`.
Guard: para una demo limpia, `down -v` y volver a sembrar; no interpretar un conteo global como "datos de la semilla".

## 2026-12-03 — Docker socket + SELinux en Fedora
Síntoma: los 3 tests de `test_infraestructura` que abren `/var/run/docker.sock` fallan con `PermissionError` dentro de `spark`, aunque el host esté en el grupo `docker`.
Causa: SELinux (Enforcing) y el mapeo de UID del contenedor: el root del contenedor no es el root del host y el socket es `root:docker 660`.
Arreglo: rerun focalizado con `docker run --security-opt label=disable --group-add <gid del socket> -u 0:<gid>`, la red de Compose, los volúmenes y el socket montado. El resto de la suite no usa el socket.
Arreglo permanente (DAG): el servicio `airflow` de Compose lleva `security_opt: label=disable`; sin eso `cerrar_lectura`/`abrir_lectura` fallan con `[Errno 13] Permission denied` aunque el socket esté montado.
Guard: si `etapa2-test` reporta exactamente 3 errores en `test_infraestructura`, revisar el socket antes de declarar rojo el pipeline.

## 2026-12-05 — `carga-inicial` sobre volúmenes viejos falla con `clinica_sk` sin referencia
Síntoma: tras `cp .env.example .env`, `etapa2-up` y la carga inicial, `transformar` da `aplicadas: 0` y `publicar` falla con `PreparadoInvalido: hechos.clinica_sk sin referencia en dim_clinica`.
Causa: `mc_raw`/`mc_warehouse` conservaban el lote `carga-inicial` y hechos de corridas de prueba; `extraer` no reextrae, `transformar` no aplica nada y `publicar` valida los hechos ya publicados contra las dimensiones del lote viejo.
Arreglo: `docker compose --profile etl down -v` antes de la primera carga (o usa otro lote y un warehouse limpio). No es un bug del pipeline.
Guard: `cp .env.example .env` no limpia volúmenes; `etapa2-up` tampoco.

## 2026-12-05 — Un `scheduled__*` falla en `validar` porque la suite vacía `_estado`
Síntoma: `validar` de una corrida diaria falla en segundos con «no existe el preparado», justo cuando se corre `etapa2-test`; las tareas de lectura fallan aparte por el socket.
Causa: `test_infraestructura._reset_universo` vacía `/data/warehouse/_estado` para aislar el universo del control y borra `preparados/<lote>` entre `transformar` y `validar` de la corrida que el scheduler tenía en cola.
Arreglo: no correr la suite destructiva con corridas del DAG encoladas; esperar a que terminen. Si ya se perdió el preparado, hay que repetir la corrida completa (clear desde `extraer`), no solo `validar`.
Guard: un `validar` que falla en ~2 s con preparado ausente y coincide con la suite no es un bug del DAG.

## 2026-12-03 — CA2 consumía las citas del seed hasta agotarlas
Síntoma: `test_CA2_recorrido_api_a_warehouse` falló con «1 not greater than or equal to 2»: quedaba una sola cita `reservada` de `clinica-norte` en el OLTP.
Causa: cada corrida de CA2 cancela una cita y reprograma otra del seed; el seed trae 4 y es versionado (no se reaplica). Entre la corrida de I-4 y la de la revisión crítica, el pozo se secó. Además, descubrir el paciente por JDBC es imposible a propósito: el rol ETL no tiene SELECT sobre `Paciente` (E2-10).
Arreglo: CA2 crea sus dos citas por la API al inicio (`POST /citas` probando agenda), descubre el paciente con `GET /pacientes` y solo usa JDBC para profesional/servicio (tablas que el ETL sí lee).
Guard: ninguna prueba de recorrido depende de filas mutables del seed; lo que la prueba muta, la prueba lo crea.

## 2026-12-03 — Extracción de prueba escribe el checkpoint compartido
Síntoma: una prueba con `ETL_RAW_DIR=/tmp` y `ETL_WAREHOUSE_DIR=/tmp` dejó el checkpoint en `mc_warehouse/_estado` y un lote que no existía en `mc_raw`.
Causa: el servicio Compose fija `ETL_ESTADO_DIR=/data/warehouse/_estado`; `Rutas` lo usa aunque el warehouse sea temporal.
Arreglo: al aislar una prueba, fijar también `ETL_ESTADO_DIR` (p. ej. `/tmp/.../_estado`); se borró el checkpoint huérfano y se repitió la extracción con las tres rutas aisladas.
Guard: no correr `extraer` real contra los volúmenes compartidos sin aislar `ETL_RAW_DIR`, `ETL_WAREHOUSE_DIR` y `ETL_ESTADO_DIR`.

## 2026-12-03 — `verificar --warehouse` conciliaba el oráculo, no el warehouse
Síntoma: el comando devolvía `estado: ok` sobre un warehouse con datos distintos del control.
Causa: las consultas usaban `FROM hecho_cita` sin calificar; la sesión quedaba en la base `default` y, al no encontrar tablas, `verificar` publicaba las vistas temporales del oráculo. La prueba “del pipeline” solo miraba el oráculo contra sí mismo.
Arreglo: `consultas.ejecutar(..., base="analitica")` califica las tablas; con `--warehouse` el CLI falla si falta `analitica.hecho_cita` y no cae al control. El modo sin `--warehouse` es explícito para las pruebas.
Guard: una conciliación debe poder fallar con datos distintos; probar la dirección negativa, no solo el `ok`.

## 2026-12-03 — `assert_true` no sirve como filtro en Spark SQL
Síntoma: `WHERE assert_true(cond)` falla con `DATATYPE_MISMATCH.FILTER_NOT_BOOLEAN`; el tipo es `VOID`.
Causa: `assert_true` es una expresión de acción, no un booleano; `WHERE` exige boolean.
Arreglo: la barrera de publicación filtra `estado = 'completo'` (devuelve vacío durante `pendiente`) en vez de intentar lanzar una excepción desde el dataset.
Guard: probar la consulta en Thrift, no solo en el SparkSession local.

## 2026-12-04 — La suite de concurrencia deshacía la migración 11
Síntoma: `TestE2_10_RolEtlLeeSoloLoAnalitico` fallaba en el gate aunque `psql` mostraba los privilegios por columna bien aplicados.
Causa: `TestMigraciones_08a10SeReaplicanSinError` reaplicaba la 09 (SELECT de tabla) y la 10, pero no la 11; al correr en el mismo paquete dejaba el rol ETL en el estado anterior.
Arreglo: la cadena de reaplicación llega hasta `11_rol_etl_columnas.sql` (`TestMigraciones_08a11SeReaplicanSinError`).
Guard: toda migración nueva del rol ETL entra en esa lista; no cortar la cadena a medias.

## 2026-12-04 — Tubería PowerShell → `psql` trunca SQL en silencio
Síntoma: aplicar una migración con `Get-Content … | docker compose exec -T db psql` parecía OK y no cambiaba privilegios.
Causa: PowerShell maltrata el SQL al tubearlo (comillas/encoding); `psql` recibe basura o nada útil.
Arreglo: `docker cp archivo.sql medicitas-db-1:/tmp/x.sql` y `psql -f /tmp/x.sql`.
Guard: nunca pipedear SQL desde PowerShell hacia `psql` del contenedor.

## 2026-12-04 — `python -c` vía docker.sock + TTY rompe comillas SQL
Síntoma: el poll de un DagRun no veía `success` aunque sqlite ya lo tenía; o parseaba dígitos basura.
Causa: comillas escapadas en `python -c` dentro del exec por socket; la salida TTY mezcla ruido.
Arreglo: escribir el script en base64 a `/tmp/*.py` en el contenedor airflow y ejecutarlo; anclar el assert a `TI success N`.
Guard: para consultas sqlite/Airflow desde `_Docker.ejecutar`, preferir archivo; no pelear comillas en `-c`.

# Revisión crítica externa — MediCitas (Etapa 2, rama `olap-dev`)

> **Snapshot histórico.** Este informe describe el commit `57fd9a3`
> (2026-12-03), **antes** de los fixes de la revisión. Hallazgos B-01, B-02,
> B-04, I-01…I-07, kill -9, SCD2 desde el OLTP, CA1 limpia y fail-closed de
> claves **ya están cerrados** en `olap-dev` (ver matriz, ROADMAP y commits
> posteriores a `03aa73b` / `37438d2` / `a3c02ad` / `1f1c790`). No usar este
> documento como estado actual de entrega; sirve como bitácora del diagnóstico.

- **Rama y commit revisados:** `olap-dev`, `57fd9a3` (`docs(etapa2): agrupa por tema pipeline, superset y rendimiento`, 2026-12-03).
- **Inicio:** `git pull --ff-only` → `Already up to date`.
- **Alcance:** contraste de `docs/etapa2/enunciado.md` y `docs/etapa1/enunciado.md` contra código, pruebas y comportamiento ejecutado. Los documentos del equipo (`ROADMAP.md`, `FEATURES.md`, `matriz-requisito-prueba.md`) se trataron como hipótesis, no como evidencia.
- **Criterio:** «cumplido» exige código y prueba que ejercite ese código. Un nombre de prueba igual al requisito no bastó: se abrió la prueba.
- Esta revisión **no modificó código** en su corrida original. El informe quedó versionado después como evidencia del hallazgo.

## 1. Resumen ejecutivo

MediCitas tiene una base técnica real y, en el camino normal, mejor de lo que sugiere su documentación desordenada. El pipeline de control procesa, deduplica, publica por particiones y registra en Hive; la corrida real del DAG y el recorrido CA2 (API → cancelar/reprogramar → DAG → warehouse) pasaron en esta máquina. La regresión de Etapa 1 también está sana en lo esencial: `gate.sh` con integración y el smoke E2E de 125 comprobaciones terminaron en verde, y la lectura focalizada de identidad, RLS, bitácora y caché no encontró una violación directa de I5–I8.

El proyecto **todavía no está listo para declararse completo contra la spec**, por tres razones que no son cosméticas. Primero, la conciliación principal tiene un falso positivo demostrable: `jobs.indicadores.verificar --warehouse /data/warehouse` no lee el warehouse (la sesión queda en la base `default`, las consultas no califican `analitica.` y el job cae a vistas temporales generadas desde `tests/oraculo.py`); ejecutado sobre el warehouse real que dejó CA2, con indicadores necesariamente distintos del control, devolvió igualmente `estado: ok`. Segundo, la publicación no cumple la atomicidad frente a lectores externos que exigen E2-8/E2-9/CA4: el pendiente solo bloquea a los jobs que usan `sesion_desde_warehouse`; Spark Thrift y Superset pueden leer dimensiones nuevas con hechos viejos o particiones a medio sustituir, y el propio contrato del equipo lo reconoce como no implementado. Tercero, faltan entregables formales de la §7: no hay tags de Etapa 1 ni de esta entrega, no hay exportación de Superset, no hay diagrama propio de arquitectura y no se localizó enlace al video en el repositorio.

A eso se suman riesgos que un evaluador puede encontrar sin salirse del guion: el DAG no reprocesa realmente un lote existente (`params.lote` vuelve a extraer y borra el lote crudo con ese id), `registrar` no corrige un `LOCATION` de catálogo que apunte al layout fixture, la cuenta ETL tiene `SELECT` a nivel de tabla sobre `"Cita"` (incluye columnas prohibidas en el lote, aunque el extractor no las selecciona), los roles de clínica conservan permisos de escritura sobre Chart/Dashboard, las cuentas Superset están atadas a las clínicas del control (`norte/sur/este`) mientras el seed real tiene `norte/centro/sur`, y Airflow/Superset se publican en todas las interfaces con credenciales por defecto conocidas.

La documentación, además, se contradice: `ROADMAP.md` dice a la vez que Etapa 2 está bloqueada y que los frentes están al 100 %; `guia.md` y `superset.md` todavía instruyen ejecutar `publicar_fixture` tras el arranque, un job que hace `DROP DATABASE analitica CASCADE` y reemplazaría el warehouse real por el fixture; la matriz requisito–prueba entregada solo cubre el frente MA. Esto daña sobre todo R5, R8 y R9: hay trabajo técnico defendible, pero la evidencia está incompleta, desactualizada o, en el caso de `verificar`, apunta al objeto equivocado.

**Veredicto:** camino normal demostrable; recuperación, conciliación por DAG y paquete formal, no. Antes de la entrega conviene corregir el falso positivo de `verificar`, cerrar el bloqueo externo de publicación, arreglar el reproceso del DAG y completar matriz, tags, video, exports y decisiones de los tres frentes.

## 2. Comandos ejecutados y resultado real

| Comprobación | Resultado real en esta revisión | Interpretación |
|---|---|---|
| `git pull --ff-only`; `git status`; `git log` | `Already up to date`, rama `olap-dev`, HEAD `57fd9a3`, árbol limpio al inicio | Versión revisada identificable por commit, no por tag |
| `git tag --list` | Sin salida | No hay tag de Etapa 1 ni de Etapa 2 (ver B-03) |
| `./scripts/gate.sh` (Git Bash) | `go vet` OK; unitarias Go OK; integración Go OK con la pila arriba; Etapa 2 en host `Ran 104 tests ... OK (skipped=41)`; `GATE: OK` | Verde, pero en el host 41 pruebas de Spark/infra se saltan: ese verde no demuestra el pipeline (ver I-08) |
| `./scripts/etapa2-test.ps1` (pila Docker arriba) | Corrida completa inicial OK; descubrimiento en contenedor `Ran 104 tests ... OK (skipped=2)`; etapa DAG real `Ran 1 test ... OK` (86,9 s); etapa CA2 `Ran 1 test ... OK` (204,6 s) | La suite pesada pasa en esta máquina y con estos volúmenes. No es una instalación limpia |
| `./scripts/e2e-smoke.sh` | `aprobadas: 125, fallidas: 0`, `E2E SMOKE: OK` | Regresión esencial de Etapa 1 verificada hoy |
| Sonda Spark: sesión de `sesion_desde_warehouse` | `current_database() = default`, `SHOW TABLES` vacío y `hecho_cita` → `TABLE_OR_VIEW_NOT_FOUND` | `verificar --warehouse` no resuelve las tablas `analitica.*` (ver B-01) |
| `jobs.indicadores.verificar --warehouse /data/warehouse --esperado control/esperado.json` sobre el warehouse real post-CA2 | `{"periodos": 6, "conciliados": 6, "discrepancias": 0, "estado": "ok"}` | Falso positivo: ese warehouse no contiene los indicadores del control; el job concilió las vistas del oráculo |
| Beeline contra Thrift | `hecho_cita` agrupado por `clinica_id` devuelve UUID (1 131 filas en el estado post-pruebas) | Confirma que el warehouse real usa UUID y que solo los datasets virtuales de indicadores traducen a `identificador` (ver I-04) |

## 3. Tabla requisito → estado → evidencia → hueco

Estados: **Cumplido** (código + prueba que lo ejercita), **Parcial** (funciona el camino normal y falta una condición de la spec), **No cumplido** (una condición obligatoria está ausente o contradicha), **No verificado** (no se pudo comprobar en esta pasada).

### 3.1 Etapa 2: E2-1…E2-12 y SCD2

| ID | Estado | Evidencia | Hueco |
|---|---|---|---|
| E2-1 Datos de origen | Cumplido | `db/migrations/08_version_cita.sql:19-24,105,123-124` (`version` nace en 1 y sube en la transacción); esquema explícito sin columnas de paciente en `etapa2/jobs/comun/esquema.py:77-129`; pruebas Go `TestE2_1_*`, `TestE2_8_ReprogramarCreaCitaEnlazadaEnUnaTransaccion`, en verde en el gate con integración | Las fotos de dimensiones se leen sin el candado de `"Cita"` (ver m-04) |
| E2-2 Incremental y punto de control | Cumplido | Candado `SHARE` + `clock_timestamp()` en `etapa2/jobs/extraccion/candado.py:42-49`; ventana keyset `(actualizadoEn, id)` en `corte.py`; el punto solo avanza tras verificar el lote (`extraer.py:84-91`); `TestE2_2_ConfirmacionTardiaQuedaPorDebajoDelMaximo` y `test_E2_2_*` | El DAG no redescubre lotes completos pendientes si se relanza desde `extraer` (ver I-01) |
| E2-3 Lotes recuperables | Parcial | Manifiesto atómico escrito al final y verificado por hash (`jobs/comun/manifiesto.py:43-86`, `jobs/extraccion/lote.py:69-95`); `test_E2_3_*` cubre sin manifiesto, estado incompleto, archivo alterado o faltante | Ninguna prueba mata el proceso extractor a mitad de escritura; reescribir un lote con el mismo id borra el anterior (`lote.py:76-80`), en tensión con «los archivos completos se conservan para auditoría» |
| E2-4 Carga inicial e incremental | Cumplido | Mismo camino para histórica (`corteDesde=null`) e incremental en `jobs/transformacion/procesar.py:168-217`; `test_E2_4_historica_mas_incremental_sin_huecos_ni_duplicados`; corrida DAG real desde `desde=2020-01-01` en `etapa2-test.ps1` | La historia dimensional anterior a la primera foto no se reconstruye (límite declarado en `docs/etapa2/pipeline/scd2.md:104-110`) |
| E2-5 Transformaciones PySpark | Cumplido | Esquema E0-1 sin coerción, cuarentena con motivo (`transformacion/validacion.py:29-96`), dedup entre ejecuciones y conflicto de versión (`dedup.py:37-95`); `test_E2_5_*`, `test_E2_8_*` en `test_transformacion.py` | `procesar` lee el warehouse por ruta sin pasar por el bloqueo de publicación; solo la secuencia del DAG lo protege (ver m-05) |
| E2-6 DAG de Airflow | Parcial | DAG con seis tareas, `@daily`, `catchup=False`, `max_active_runs=1`, `retries=2` (`etapa2/airflow/dags/etl_medicitas.py:36-106`); corridas reales en verde dentro de `etapa2-test.ps1` | `verificar` no concilia por defecto y, con `conciliar=true`, no lee el warehouse (B-01); `params.lote` no selecciona un lote existente (I-01); no hay prueba ejecutada de tarea que falla, reintento de Airflow ni disparo programado |
| E2-7 Warehouse | Parcial | Seis tablas externas Parquet, hecho particionado `anio/mes` (`etapa2/ddl/01_metastore.sql:6-81`); registro y `MSCK`/`ADD`/`DROP` en `jobs/catalogo/registrar.py:67-121`; consulta por nombre tras reiniciar Metastore/Thrift en `test_infraestructura.py` | `CREATE ... IF NOT EXISTS` no corrige un `LOCATION` fixture previo; la prueba lo compensa con `DROP TABLE` manual (`test_infraestructura.py:490-497`) y el DAG no (ver I-02) |
| E2-8 Actualizaciones idempotentes | **No cumplido** | La mitad de idempotencia sí está: staging validado, reconstrucción solo de particiones afectadas conservando ajenas, diario, generación y no-op de lote repetido (`jobs/publicacion/publicar.py:63-222`, `staging.py:340-418`); `test_E2_8_*` | La spec exige que durante publicación/recuperación no se sirvan parciales «ni desde Superset ni desde su caché». Thrift y Superset no pasan por el bloqueo y el equipo lo declara no resuelto (`docs/etapa2/contratos.md:90-102`). Ver B-02 |
| E2-9 Indicadores | Parcial | Fórmulas correctas en `jobs/indicadores/consultas/{a,b,c,d}.sql` y en los virtuales de `superset/crear_dashboard.py:80-156`; dashboard con 4 gráficos, filtros clínica/año/mes y tarjeta de última carga; `test_E2_9_dashboard_datos_*` concilia norte 2026-10 vía API de Superset | `verificar` no lee el warehouse (B-01); la tarjeta `ind_ultima_carga` filtra por UUID contra cláusulas de slug (I-04); inspección visual y refresco con el tablero abierto, no verificados |
| E2-10 Aislamiento y privacidad | Parcial | Sin columnas de paciente/nota/contacto en el lote (`esquema.py:17-39`, `test_E2_10_*` de extracción); rol ETL de solo lectura por tablas (migraciones 09–10); RLS Superset y caché apagada (`superset/superset_config.py`, `crear_dashboard.py:390-419`); las 6 pruebas de `test_aislamiento.py` pasan en contenedor | Sin fuga demostrada, pero: privilegio de columnas de la cuenta ETL (I-03), escritura Chart/Dashboard y mapeo de clínicas real (I-04), consolas publicadas con credenciales por defecto (I-05) |
| E2-11 Ejecución local | Parcial | Un solo Compose con OLTP + Metastore + Thrift + Airflow + Superset; bootstrap de Superset en el `CMD` (`etapa2/superset/Dockerfile:34-36`); `scripts/etapa2-up.sh:16-24` levanta y espera salud; reinicios de componentes probados en `test_infraestructura.py` | No verificado desde una instalación limpia con volúmenes nuevos en esta revisión; la guía todavía manda publicar el fixture tras el arranque (B-04) y el README sigue siendo el de Etapa 1 |
| E2-12 Optimización medida | Cumplido | `jobs/indicadores/benchmark.py`: 5 000 000 de hechos deterministas, 1 calentamiento + 5 corridas alternadas por variante, equivalencia de resultados exigida (líneas 214-292); informe con host, planes y limitaciones en `docs/etapa2/rendimiento/informe.md:20-80` (448 ms → 169 ms) | El script que debe reproducirlo escribe los artefactos en rutas viejas tras la reorganización de docs (I-09); el generador no expone semilla |
| SCD2 (módulo de tres) | Parcial | `jobs/transformacion/scd2.py`: una versión por cambio de especialidad, `[vigente_desde, vigente_hasta)`, una actual, SK por `(clinica, profesional, vigente_desde)`, asociación por `creado_en`; 4 pruebas en `test_control.py` y 5 en `test_transformacion.py`, incluido cambio de estado sin mover el hecho | Ninguna prueba produce el cambio desde el OLTP real: la API solo permite `PATCH` de `activo` (`api/internal/catalogo/profesionales.go:447-466`); el cambio existe en el control CSV y en snapshots fabricados. Sin endpoint ni escenario SQL versionado, el SCD2 queda dormido en el sistema real |

### 3.2 Criterios de aceptación CA1–CA8

| ID | Estado | Evidencia | Hueco |
|---|---|---|---|
| CA1 Instalación limpia | Parcial | Checklist del equipo con proyecto Compose aparte (`docs/etapa2/guia.md:106-120`, firmado 2026-12-02); pruebas de reinicio de Metastore, Thrift y Superset en `test_infraestructura.py:297-570` | El paso 3 de esa checklist es `publicar_fixture`, no el procedimiento actual (carga inicial → DAG → consulta). En esta revisión no se hizo instalación con volúmenes vacíos: **no verificado en limpio** |
| CA2 Recorrido real | Cumplido | `test_CA2_recorrido_api_a_warehouse` (`test_infraestructura.py:706-780`): cancela y reprograma por la API, corre el DAG real y comprueba por Thrift `cancelada`, `version_aplicada+1`, original `reprogramada` e hija por `cita_origen_id`. Ejecutado hoy: OK (204,6 s) | El DAG se dispara con `conciliar: False`; la conciliación de indicadores de ese recorrido no se comprueba ahí |
| CA3 Repetición | Cumplido | Duplicado exacto y versión atrasada en el control (`etapa2/control/README.md:20-22`); `test_E2_3_lote_repetido_no_duplica`, publicación repetida no-op (`publicar.py:101-110`) y suite completa en verde | Repetir **desde el DAG** con `params.lote` no es el mismo camino: vuelve a extraer (I-01) |
| CA4 Recuperación | **No cumplido** | La publicación interrumpida con mock deja pendiente, bloquea a `verificar --warehouse` y el reintento completa sin perder ajenas (`etapa2/tests/test_publicacion.py:266-309`) | La spec pide interrumpir la extracción durante la escritura, interrumpir una tarea tras procesar parte del trabajo y verificar que **las consultas** permanecen bloqueadas. No se mata ningún proceso, no se interrumpe ninguna tarea de Airflow y el bloqueo probado no alcanza a Thrift ni a Superset (B-02) |
| CA5 Calidad y orden | Cumplido | Cuarentena con motivo (`validacion.py:50-96`), versión atrasada no revierte (`dedup.py:89-95`), `test_E2_5_*` y contadores del control (27 leídas, 4 rechazadas, 13 hechos) | La clasificación de rechazos se prueba sobre lotes escritos por el propio harness, no sobre una extracción JDBC interrumpida |
| CA6 Conciliación | Parcial | `esperado.json` calculado a mano y documentado (`etapa2/control/README.md:29-50`); SQL de indicadores contra ese esperado y dashboard contra norte 2026-10 vía Superset | La conciliación «del pipeline» de `test_E2_6_corrida_completa_concilia_y_publica` pasa por el falso positivo de B-01: solo el conteo total (13) y `ultima_carga` se verifican contra el warehouse. Visualización en Superset y actualización del tablero tras un lote: no verificadas visualmente |
| CA7 Aislamiento | Parcial | `test_aislamiento.py:219-316`: gráfico, dataset, parámetro manipulado, caché fría y 403 en dataset/conexión/SQL Lab, con control positivo de admin. En verde en contenedor | Todo sobre el universo del control. La cuenta `clinica_este` no corresponde a ninguna clínica del seed real (`clinica-centro`) y la `clinica_centro` no existe (I-04); no se intenta editar dashboard/RLS ni consultar el dataset físico |
| CA8 Regresión y medición | Cumplido | Gate con integración en verde y `e2e-smoke.sh` 125/125 ejecutados hoy; experimento E2-12 con resultados equivalentes | El smoke no forma parte de `gate.sh`; el manejo de deadlock `40P01` de Etapa 1 no está implementado (I-07) |

### 3.3 Rúbrica R1–R9 (nivel sugerido y qué falta para el máximo)

| ID | Nivel sugerido | Evidencia que lo respalda hoy | Qué falta para Excelente |
|---|---|---|---|
| R1 Extracción por lotes (12) | Parcial | Corte con candado, empate por `id`, confirmación tardía y manifiesto probados (E2-1…E2-3) | Demostrar recuperación de una extracción interrumpida en proceso real y que un lote completo pendiente no se pierde al relanzar el DAG |
| R2 ETL con Spark (15) | Bueno | Histórica + incremental concilian en el control; validación, cuarentena, dedup entre ejecuciones y control de versiones probados | Que la conciliación lea el warehouse de verdad (B-01) y una prueba de cambio SCD2 originado en el OLTP |
| R3 Airflow (11) | Parcial | DAG real en verde, dependencias, `max_active_runs=1`, reintentos configurados | Demostrar falla + reintento sin duplicar, disparo programado y reproceso de lote/periodo sin re-extraer ni borrar crudos (I-01, I-06) |
| R4 Warehouse e indicadores (15) | Parcial | Estrella Parquet catalogada, particiones conservando ajenas, cuatro indicadores conciliados vía Superset | Cerrar la publicación sin parciales visibles para Thrift/Superset (B-02); el descriptor de Parcial menciona expresamente «no se demuestra la recuperación de una publicación parcial» |
| R5 Calidad, seguridad y pruebas (7) | Parcial | Pruebas ejecutables por requisito y regresión 125/125; sin fuga demostrada | Matriz requisito–prueba–evidencia completa (hoy solo frente MA), independencia del oráculo en `verificar` y cobertura de las rutas de aislamiento reales. Es el descriptor Parcial de la rúbrica: «parte de los resultados esperados proviene del mismo cálculo que se pretende verificar» |
| R6 Optimización (5) | Bueno | 5 corridas por variante, orden alternado, equivalencia verificada, plan con `PartitionFilters`, dispersión y límites declarados | Que `scripts/etapa2-bench.sh` vuelva a dejar los artefactos donde el informe los enlaza (I-09) y declarar la semilla del generador |
| R7 SCD2 (5) | Bueno | Versiones sin solape, SK estables, asociación por `creado_en`, repetir el cambio y cambiar el estado probados | Una demostración con el cambio producido en el OLTP y recorrido extractor → SCD2 → hecho; ADR del frente CR escrito |
| R8 Argumentación y defensa (15) | **No verificado** | `plan-trabajo.md` reparte frentes EL/CR/MA; hay ADR detallados solo de MA (MA-D1…MA-D16) | Las decisiones de EL y CR están «Por escribir» (`docs/etapa2/decisiones.md:183-195`). La defensa individual no se puede evaluar desde el repo; hoy dos de tres integrantes no tienen sustento escrito de sus alternativas |
| R9 Profesionalidad (15) | Parcial | Compose reproducible sobre volúmenes existentes, commits convencionales en su mayoría, declaración de IA presente | Tag de Etapa 1 y de esta entrega, video enlazado, exportación de Superset, diagrama de arquitectura, README de la entrega y matriz completa (B-03, I-10) |

### 3.4 Regresión Etapa 1: invariantes I1–I8

Revisión focalizada de código más gate con integración y smoke 125/125. No se encontró violación directa de I1–I8 en el camino principal.

| Invariante | Estado | Evidencia |
|---|---|---|
| I1/I2 Sin solape profesional/paciente | Cumplido | `EXCLUDE USING gist` con traducción `23P01 → 409` (`api/internal/platform/postgres/errors.go:38-42`); carrera de 5 clientes con una sola ganadora y fase 7 del smoke |
| I3 Dentro de horario y fuera de bloqueos | Cumplido | Trigger + candado de agenda (migración 07); `TestI3_CarreraCitaYBloqueoSerializada` |
| I4 Duración fijada por el servicio | Cumplido | Trigger `CitaPreparar`; la API no acepta duración en el cuerpo |
| I5 Tenant desde la BD | Cumplido | `identidad.ClinicaFromContext` toma `DomainUser` resuelto por `idpSub` (`api/internal/identidad/tenant.go:18-28`, `usuarios.go:47-80`); el claim `clinica_id` que no coincide con la BD se rechaza (`usuarios.go:130-146`); GUC + `SET ROLE` por petición (`platform/postgres/postgres.go:139-219`). Sin rutas que deriven el tenant de `?clinicaId=` en la lectura focalizada |
| I6 Bitácora append-only | Cumplido | Solo `INSERT` en `platform/audit/audit.go:63-95`; lecturas de paciente/nota se registran antes de responder y sin recorder no se sirve el dato (`pacientes.go:198-210,285-298`; `notas.go:282-314`); el smoke exige rechazo de `UPDATE`/`DELETE`/`TRUNCATE` por el motor |
| I7/I8 Caché tras COMMIT y sin contradecir la BD | Cumplido | Invalidación después de que el store confirma, en reservar/reprogramar/cancelar/desenlace (`api/internal/citas/citas.go:392-397,429-436,473-478,511-516`); el snapshot se valida contra la versión autoritativa antes de servirse (`platform/availabilitycache/cache.go:76-130,190-226`) |

La matriz RF17 también se sostiene en el código: `identidad.Secure` encadena permiso del JWT, usuario de dominio y permiso del rol de BD (`usuarios.go:149-166`), y `httpapi/arquitectura_test.go:44-121` mantiene vacía la lista de imports dominio→dominio fuera de `platform`, `identidad` y `permisos`.

## 4. Hallazgos

### 4.1 Bloqueantes

#### B-01 — `verificar --warehouse` no lee el warehouse: la conciliación principal es un falso positivo

- **Evidencia:** las consultas de `etapa2/jobs/indicadores/consultas.py:10-15,36-39` usan tablas sin calificar (`FROM hecho_cita`). `verificar.py:132-141`, si no encuentra tablas, llama a `publicar_control(spark)`, que crea vistas temporales desde `tests/oraculo.py` (`jobs/indicadores/fixture.py:289-309`). La sonda ejecutada en esta revisión mostró `current_database() = default` y `TABLE_OR_VIEW_NOT_FOUND` para `hecho_cita`; aun así, contra el warehouse real post-CA2 el comando devolvió `estado: ok`.
- **Requisitos:** E2-9, CA6, R2, R5. `test_E2_6_corrida_completa_concilia_y_publica` afirma conciliar el pipeline, pero de los indicadores solo verifica el oráculo contra sí mismo; del warehouse solo comprueba el conteo total y `ultima_carga`.
- **Arreglo:** con `--warehouse`, hacer `USE analitica` (o calificar `analitica.` en las cuatro consultas) y **fallar** si las tablas no existen; eliminar el fallback a `publicar_control` del camino con warehouse, o dejarlo solo tras un flag explícito `--control-local`. Añadir una prueba que primero deje el warehouse con valores distintos del control y exija `discrepancia`, y después publique el control y exija `ok`.

#### B-02 — Durante la publicación, Superset y Spark Thrift pueden servir resultados parciales

- **Evidencia:** el contrato interno lo admite: «Spark Thrift y Superset no pasan por ese helper… hoy no está implementado y no se declara resuelto» (`docs/etapa2/contratos.md:90-95`). En `jobs/publicacion/publicar.py:148-190` se aplican dimensiones, luego particiones una a una, después `ultima_carga` y generación, y el pendiente se borra recién en la línea 210. En el DAG, `registrar` va después de `publicar` (`etl_medicitas.py:82-88,106`), así que también hay ventana con el warehouse ya cambiado y el catálogo sin particiones nuevas. La prueba de interrupción solo bloquea a `jobs.indicadores.verificar` (`test_publicacion.py:287-300`), no a un lector Thrift ni a la API de Superset.
- **Requisitos:** E2-8, E2-9, CA4, R4.
- **Arreglo:** elegir una de dos: (a) bloqueo externo real durante `publicar + registrar` (detener o revocar lectura de `spark-thrift`/`superset` y reabrir solo tras registrar con éxito), o (b) publicar en una generación nueva y conmutar el catálogo al final. Añadir la prueba CA4 que la spec pide: interrumpir tras la primera partición e intentar leer por Beeline/Thrift y por la API de Superset exigiendo error o bloqueo, nunca filas mezcladas.

#### B-03 — Entregables formales de la §7 ausentes del repositorio

- **Evidencia:** `git tag --list` no devuelve ningún tag, pese a que el enunciado pide identificar la versión de Etapa 1 y la de esta entrega (§2 y §7.1). `etapa2/superset/assets/` solo contiene `README.md`: no hay exportación de datasets/gráficos/dashboard, solo el script que los crea. No hay ningún archivo `*.excalidraw` ni diagrama propio de arquitectura de Etapa 2. No se localizó enlace al video en `README.md` ni en `docs/etapa2/`; el propio `ROADMAP.md:121-129` declara MA-8 parcial y el video pendiente.
- **Requisitos:** §7.1–§7.4, R9. Lo no localizado fuera del repo (p. ej., un video en otra plataforma sin enlazar) queda como **no verificado**, no como inexistente.
- **Arreglo:** tag anotado para la entrega de Etapa 1 y otro para esta, exportar datasets/gráficos/dashboard de Superset al formato versionado que el bootstrap importa, enlazar el video desde el README y entregar el diagrama de arquitectura en Markdown o editable.

#### B-04 — La guía operativa todavía ordena destruir el warehouse real con `publicar_fixture`

- **Evidencia:** `docs/etapa2/guia.md:40-53` presenta `python -m jobs.indicadores.publicar_fixture` como job normal y afirma que `etapa2-up` lo ejecuta al final; `docs/etapa2/superset/superset.md:84-85` repite que tras `etapa2-up`, `publicar_fixture` recrea `analitica`. Pero `scripts/etapa2-up.sh:2-4,16-24` ya no lo ejecuta, y `publicar_fixture.py:53-56` hace `DROP DATABASE IF EXISTS analitica CASCADE` y recrea la base en `/data/warehouse/analitica/` desde el oráculo. Un evaluador que siga la guía después de correr el DAG reemplaza los hechos del pipeline por el fixture sin ningún aviso.
- **Requisitos:** E2-11, CA1, R9.
- **Arreglo:** retirar `publicar_fixture` de todos los comandos operativos, renombrarlo o protegerlo como ayuda exclusiva de pruebas (p. ej., exigir una variable `E2_SOLO_PRUEBAS=1`) y reescribir la checklist CA1 con el procedimiento vigente: arranque, carga inicial, DAG, consulta por Thrift, reinicio y dashboard.

### 4.2 Importantes

#### I-01 — El reproceso del DAG vuelve a extraer, borra el lote crudo y puede huérfanar lotes pendientes

- **Evidencia:** `etl_medicitas.py:49-57` pasa `params.lote` a `extraer`; sin `--desde`, el extractor parte del punto de control ya avanzado (`extraer.py:113-115`), y `escribir_lote` borra el directorio si el id ya existe (`lote.py:76-80`). Es decir, «reprocesar el lote X» desde Airflow no procesa el lote X: lo sustituye por la ventana nueva, normalmente vacía. Además, el punto de control avanza al persistir el lote (`extraer.py:87-91`), pero ningún job usa `manifiesto.listar_listos` fuera de una prueba: si una corrida posterior se relanza desde `extraer`, un lote completo aún no aplicado queda huérfano. Los comandos documentados `extraer --lote auto` (`guia.md:44`, `scripts/etapa2-up.sh:27`) crean literalmente un lote llamado `auto`.
- **Requisitos:** E2-2, E2-3, E2-6, CA3, R1, R3.
- **Arreglo:** si `params.lote` nombra un lote crudo completo existente, saltar la extracción y seguir desde `transformar`; implementar el barrido de lotes listos no aplicados antes de extraer; tratar `auto` como centinela real o eliminar el flag de la documentación.

#### I-02 — `registrar` no corrige la ubicación del catálogo si ya existe una tabla fixture

- **Evidencia:** el DDL usa `CREATE EXTERNAL TABLE IF NOT EXISTS ... LOCATION '${ETL_WAREHOUSE_DIR}/<tabla>'` (`etapa2/ddl/01_metastore.sql:6-27` y siguientes) aplicado tal cual por `registrar.py:67-70`. Si el Metastore ya tiene `analitica.hecho_cita` apuntando a `/data/warehouse/analitica/...` (layout fixture), registrar no lo mueve y Superset sigue leyendo el fixture. La prueba compartida lo resuelve a mano con `DROP TABLE IF EXISTS` antes de registrar (`test_infraestructura.py:490-497`); el DAG no hace ese DROP.
- **Requisitos:** E2-7, CA1, R4.
- **Arreglo:** en `registrar`, comparar el `LOCATION` actual de cada tabla con el esperado y recrear o alterar la tabla externa cuando difiera; probarlo registrando primero el layout fixture y después el del pipeline sin DROP manual.

#### I-03 — La cuenta de extracción puede leer columnas que el contrato prohíbe copiar

- **Evidencia:** la migración 09 concede `GRANT SELECT` a nivel de tabla sobre `"Cita"` (`db/migrations/09_rol_etl.sql:42-48`). Eso incluye `"pacienteId"`, `"motivoCancelacion"` y `"canceladaPorUsuarioId"`, columnas que el propio contrato E0-1 excluye del lote (`jobs/comun/esquema.py:77-93`) y que E2-10 prohíbe copiar a crudos, warehouse y logs. El extractor se comporta bien (SELECT explícito), pero la credencial que viaja en los contenedores `spark` y `airflow` puede leerlas. La prueba `TestE2_10_RolEtlLeeSoloLoAnalitico` solo comprueba privilegios por tabla (`origen_etl_integration_test.go:133-150`), no por columna.
- **Requisitos:** E2-10, R5.
- **Arreglo:** sustituir el `GRANT SELECT` sobre `"Cita"` (y revisar las demás fuentes) por privilegios por columna con la lista exacta de E0-1, y extender la prueba con `has_column_privilege` exigiendo `false` para las columnas prohibidas.

#### I-04 — Superset: permisos de escritura sin probar, cuentas que no coinciden con las clínicas reales y tarjeta de última carga filtrada por la clave equivocada

- **Evidencia:** `aplicar_rls.py:43-55` solo retira `can_write/can_delete/can_edit` sobre Dataset, Database y RLS; Chart y Dashboard conservan la escritura de Gamma. La documentación solo admite el gráfico guardado (`docs/etapa2/superset/seguridad.md:73-77`) y la prueba intenta `PUT` de dataset, `PUT` de conexión y SQL Lab, no `PUT` de dashboard/chart/RLS (`test_aislamiento.py:277-303`). Las cuentas son `clinica_norte/sur/este` (`seguridad.md:9-15`), pero el seed real crea `clinica-norte`, `clinica-centro` y `clinica-sur` (`seed/catalog.py:56-58`): tras el pipeline real, `clinica_este` ve vacío y `clinica-centro` no tiene cuenta. Además, el virtual `ind_ultima_carga` expone `c.clinica_id` (UUID de `dim_clinica`) mientras los demás virtuales exponen `dc.identificador` (`crear_dashboard.py:80-95` frente a `145-156`), así que la RLS por slug y el filtro nativo de clínica dejan la tarjeta vacía para las cuentas de clínica.
- **Requisitos:** E2-9, E2-10, CA6, CA7.
- **Arreglo:** retirar también la escritura sobre Chart/Dashboard o justificarla y probarla; generar roles/cuentas desde `dim_clinica` real (identificador) en el bootstrap; usar `identificador` en `ind_ultima_carga`; añadir una prueba de aislamiento sobre datos del pipeline real, no solo del control.

#### I-05 — Consolas administrativas publicadas en todas las interfaces con credenciales por defecto conocidas

- **Evidencia:** Airflow y Superset publican `"${AIRFLOW_PORT:-8081}:8080"` y `"${SUPERSET_PORT:-8088}:8088"` sin `127.0.0.1` (`docker-compose.yml:312-314,368-372`), mientras db, Redis y Thrift sí están en loopback. Los valores por defecto son `admin/admin` en Airflow y Superset y contraseñas de clínica iguales al usuario (`docker-compose.yml:324-325,376-386`; `.env.example:61-78`). Con la cuenta admin de Superset no aplica RLS: quien alcance el puerto con la credencial publicada en el repo ve todas las clínicas.
- **Requisitos:** E2-10 («las consolas administrativas son herramientas del evaluador», «mantener credenciales fuera del repositorio»).
- **Arreglo:** publicar Airflow/Superset/Keycloak también en loopback por defecto, y fallar el arranque si las contraseñas administrativas quedan en su valor de ejemplo.

#### I-06 — Airflow: la falla, el reintento y el disparo programado no están demostrados

- **Evidencia:** `test_dag.py:156-203` carga el DAG con stubs y aserta textos de comandos, `retries=2` y orden; no ejecuta Airflow. Las corridas reales de `etapa2-test.ps1` disparan manualmente y solo el camino feliz. No hay ninguna prueba que haga fallar una tarea, compruebe que las dependientes no aparentan éxito ni que el reintento no duplique, ni ninguna que espere un disparo del scheduler `@daily`.
- **Requisitos:** E2-6, CA4, R3 (su descriptor Excelente exige «una prueba de falla y reintento»).
- **Arreglo:** prueba de integración que inyecte una falla en `transformar` o `publicar`, verifique el estado `failed`, reintente la tarea y concilie el resultado final; registrar además una corrida programada o justificar por qué basta la configuración.

#### I-07 — El deadlock de PostgreSQL (`40P01`) termina en 500, no en 409

- **Evidencia:** el traductor de errores solo reconoce `23505`, `23503`, `23502`, `23514`, `23P01` y `P0001` (`api/internal/platform/postgres/errors.go:13-49`); `mapCitaMutacionError` devuelve el resto envuelto (`api/internal/citas/citas.go:260-285`) y `respondCitaError` cae en `500` (líneas 328-340). El informe de Etapa 1 afirma lo contrario: «la API responde 409 o reintenta» (`docs/etapa1/informe-pruebas.md:308-310`).
- **Requisitos:** Etapa 1 (conflicto y deadlock), CA8.
- **Arreglo:** traducir `40P01` (y valorar `40001`) a `409` en el traductor compartido, con prueba unitaria del mapeo y, si se puede, una integración que fuerce el deadlock entre dos agendas.

#### I-08 — Calidad de las pruebas: el gate puede estar verde sin pipeline, y varias pruebas dependen del orden o prueban una maqueta

- **Evidencia:** `scripts/gate.sh:30-45` imprime `OMITIDA` si la pila no responde o falta Python, y sigue hasta `GATE: OK`; en el host, las 104 pruebas de Etapa 2 terminaron `OK (skipped=41)`. `test_superset_dashboard.py:1-6` declara que la prueba de datos exige «el fixture ya publicado (`test_indicadores` corre antes por orden de nombre)». Las pruebas de infraestructura comparten y mutan el mismo warehouse/Metastore/Superset: `test_E2_7_catalogo_compartido_tras_reiniciar` deja restaurada la fixture al terminar (`test_infraestructura.py:505-513`) y `_reset_universo` borra tablas y estado conservando solo `punto_control.json` (líneas 600-620). Los indicadores «de Spark» se prueban sobre vistas temporales del oráculo (`test_indicadores.py:62-69`), la interrupción de publicación se simula con `mock.patch` sobre una función interna (`test_publicacion.py:272-283`) y el DAG se prueba con stubs (`test_dag.py:150-155`).
- **Requisitos:** R5, CA4, CA6 y la trazabilidad requisito ↔ prueba.
- **Arreglo:** que el gate falle (o reporte `NO DEMOSTRADO` en la salida final) cuando integración o Spark se omiten; aislar el estado por prueba o declarar la dependencia con fixtures explícitas; renombrar las pruebas según lo que realmente ejercitan (vista de oráculo, stub, mock) y reservar el nombre del requisito para la prueba de integración.

#### I-09 — El experimento E2-12 ya no se reproduce con su propio script

- **Evidencia:** tras la reorganización `57fd9a3`, `scripts/etapa2-bench.sh:20-35` sigue escribiendo `--salida /resultados/rendimiento-mediciones.md` y `--planes /resultados/rendimiento-planes.txt` (rutas viejas), mientras el post-proceso busca `docs/etapa2/rendimiento/mediciones.md` y `planes.txt`. Una corrida nueva dejaría los artefactos fuera de la carpeta enlazada por el informe y el bucle copiaría los archivos viejos sobre sí mismos. Además, el benchmark registra vistas temporales (`benchmark.py:204-208`), no el catálogo, y el generador acepta `--filas` y `--repeticiones` pero no semilla (`benchmark.py:255-263`).
- **Requisitos:** E2-12, §4 (volumen y semilla), R6.
- **Arreglo:** corregir las rutas del script, añadir `--semilla` (aunque la generación siga siendo determinista, declararla) y decir en el informe que la medición es sobre vistas temporales equivalentes, no sobre el catálogo Hive.

#### I-10 — Matriz incompleta, deriva docs ↔ código y decisiones de dos frentes sin escribir

- **Evidencia:** `docs/etapa2/matriz-requisito-prueba.md:1-23` se titula «frente MA» y solo cubre E2-6, E2-7, E2-9, E2-10, E2-11, CA1, CA2, CA6 y CA7: faltan E2-1…E2-5, E2-8, E2-12, SCD2, CA3, CA4, CA5 y CA8, que la §7.2 exige en una sola matriz. `ROADMAP.md:12-18` afirma que Etapa 2 está «bloqueada por decisiones y Compose del docente» y, a la vez, declara los frentes al 100 % y la corrida del DAG verificada; también conserva «319 funciones Test, 7 migraciones» cuando hoy son 324 y 10. `FEATURES.md:88-91` dice de CR-5 «No hay estrella publicada ni pipeline completo» tras documentar la integración I-1…I-4. `docs/etapa2/pipeline/warehouse.md:245-254` sostiene que CR-6/7/8 no se probaron contra el OLTP ni con Airflow. `docs/etapa2/contratos.md:265-270` mantiene como pendiente bloqueante la corrida I-2 ya ejecutada. Las decisiones de EL y CR están «Por escribir» (`docs/etapa2/decisiones.md:183-195`). El README sigue titulándose «Etapa 1 (OLTP)» (`README.md:1-13`) y la Etapa 2 entra solo como enlace a la guía.
- **Requisitos:** §7.2, R5, R8, R9.
- **Arreglo:** una matriz única E2/SCD2/CA con prueba y evidencia por fila; pasar `ROADMAP/FEATURES/warehouse/contratos` a su estado real o archivar lo superado; escribir los ADR de EL y CR con alternativas descartadas; que el README de la entrega describa el arranque completo de ambas etapas.

### 4.3 Menores

#### m-01 — Deriva dentro de los artefactos de Superset

El dashboard se describe a sí mismo como «Indicadores E2-9 **del fixture analitica**» (`crear_dashboard.py:458-462`) aunque desde I-3 se alimenta del pipeline. `docs/etapa2/superset/superset.md:5-6,129` afirma que los gráficos «consumen las mismas consultas Spark SQL que viven en `consultas/`», pero en realidad son copias embebidas en `VIRTUALES` (`crear_dashboard.py:80-156`): hay dos fuentes de verdad para las fórmulas y nada impide que diverjan. Arreglo: generar los virtuales desde los archivos `consultas/*.sql` o declarar la copia y probar equivalencia entre ambas.

#### m-02 — Frontera producción/prueba cruzada en los jobs

`jobs.indicadores.verificar` importa `jobs.indicadores.fixture`, que a su vez carga `etapa2/tests/oraculo.py` en tiempo de ejecución (`fixture.py:40-47`). Que un job de producción dependa del directorio de pruebas es lo que hace posible el falso positivo de B-01 y rompe el despliegue si `tests/` no se monta. Arreglo: mover el oráculo/fixture fuera de `jobs/` (solo pruebas) y que ningún CLI de producción lo importe.

#### m-03 — Métricas de Etapa 1 desactualizadas en su propio informe

`docs/etapa1/informe-pruebas.md:18-24` declara 319 funciones `Test` y 7 migraciones; hoy son 324 y 10 (`01`–`10`). También afirma en pasado un conjunto de validaciones «que requieren la pila» como pendientes de ejecutar (líneas 418-440) cuando el smoke y la integración corren en verde. Arreglo: actualizar cifras y resultados o citar el comando que las genera.

#### m-04 — Las fotos de dimensiones no comparten el corte consistente de las citas

El candado solo bloquea escritores de `"Cita"` (`candado.py:8-17,42-49`); `Profesional`, `Servicio`, `Especialidad` y `Clinica` se leen por JDBC en conexiones separadas mientras pueden cambiar (`extraer.py:77-82`). No se demostró pérdida de citas, y la ventana de citas sí es consistente, pero la foto dimensional de un lote puede ser posterior a su corte. Arreglo: extender el `LOCK ... SHARE` a las tablas de dimensiones durante la extracción o documentar el límite con su efecto sobre el SCD2.

#### m-05 — `procesar` y `publicar` no comparten el mismo protocolo de bloqueo

`procesar` entra con `sesion_prueba` (`procesar.py:220-229`) y lee los hechos publicados directamente por ruta (`procesar.py:179-185`), sin comprobar `publicacion.pendiente.json`. En el DAG no ocurre porque las tareas son secuenciales, pero dos CLI manuales en paralelo pueden preparar un lote contra un warehouse a medio publicar. Arreglo: que `procesar` use también la sesión con bloqueo o compruebe el pendiente antes de leer los publicados.

#### m-06 — Código muerto y duplicación de instrucciones de agente

`identidad.RequireRole` (`api/internal/identidad/auth.go:289`) solo lo ejercitan las pruebas; ningún router lo usa (las rutas van por `Secure`). `CLAUDE.md` y `GEMINI.md` son copias byte a byte de `AGENTS.md`: el día que una cambie, las otras dos mentirán. Arreglo: eliminar el helper o documentarlo como API de pruebas, y dejar un solo archivo de instrucciones con enlaces desde los demás.

#### m-07 — Una mutación de paciente puede quedar confirmada y aun así responder error de bitácora

En `updatePaciente`, el store ya confirmó el cambio cuando el handler registra la lectura previa a responder (`api/internal/pacientes/pacientes.go:267-298`): si ese registro falla, el cliente recibe `500` por un cambio que sí ocurrió. No viola I6 (sin rastro no se sirve el dato), pero la semántica HTTP es engañosa. Arreglo: registrar dentro de la misma transacción de la mutación o fault-injection test que fije el comportamiento esperado.

#### m-08 — El contador de periodos conciliados de `verificar` puede mentir en el detalle

`conciliados` se calcula como `n_periodos - len(fallos)` (`verificar.py:145-155`): dos fallos en el mismo periodo descuentan dos periodos. No afecta al `ok/discrepancia`, pero el JSON que Airflow guarda en XCom puede reportar menos periodos conciliados de los reales. Arreglo: contar periodos distintos sin fallos.

## 5. No verificado

Explícitamente **no verificado** en esta pasada, con el porqué:

1. **Instalación limpia (CA1 completo).** No se levantó un proyecto Compose nuevo con volúmenes vacíos para no destruir el estado de la pila en uso. La evidencia es la pila existente sana, `etapa2-test.ps1` en verde y la checklist histórica del equipo, cuyo procedimiento ya no coincide con el actual (B-04).
2. **Inspección visual del dashboard y refresco con el tablero abierto tras un lote (CA6).** Las pruebas consultan la API de Superset; nadie abrió el tablero en un navegador en esta revisión. El equipo también lo declara no verificado.
3. **Interrupción real de procesos.** No se mató el extractor a mitad de escritura, ni una tarea de Airflow a mitad de trabajo, ni el publicador a mitad de partición: la evidencia existente es por estado en disco y por mock (CA4).
4. **Disparo programado de Airflow.** El DAG declara `@daily`, pero no se esperó a un disparo del scheduler ni se revisó un historial de corridas programadas.
5. **Deadlock real entre dos sesiones.** El hueco de `40P01` (I-07) se demuestra por lectura de código y ausencia del SQLSTATE en el traductor; no se forzó un deadlock contra la pila.
6. **Cambio de especialidad real en el OLTP que alimente el SCD2.** No existe endpoint para hacerlo y no se ejecutó un `UPDATE` directo seguido de extractor → transformación → publicación.
7. **Ataques de escritura sobre dashboard/RLS en Superset.** Se inspeccionaron los permisos efectivos del rol y el código que los construye; no se intentó un `PUT` de dashboard para no modificar el estado durante una revisión declarada sin cambios.
8. **Reejecución del benchmark de 5 000 000 de filas.** Se revisaron código, informe, mediciones y planes versionados; no se volvió a correr (el script, además, tiene las rutas de salida rotas, I-09).
9. **Defensa individual, video y canales externos (R8 y parte de R9).** No son evaluables desde el repositorio. El video no se localizó enlazado; puede existir fuera del repo.
10. **Contenido del `.env` local, paquete de TecDigital y acceso del evaluador al repositorio remoto.** Solo se revisaron `.env.example`, Compose y el árbol versionado; no se leyeron secretos locales.
11. **Auditoría exhaustiva línea por línea de los 11 módulos Go.** La regresión de Etapa 1 se apoya en lectura focalizada de identidad/RLS/auditoría/caché, la prueba de arquitectura, el gate con integración y el smoke; no es una auditoría formal de seguridad ni una revisión del 100 % de los handlers.

## 6. Las 5 acciones de mayor impacto

1. **Corregir `verificar` para que lea `analitica.*` y nunca caiga al oráculo con `--warehouse`** (B-01), con la prueba de doble dirección: warehouse distinto del control → discrepancia; control publicado → ok. Es el arreglo que más credibilidad devuelve por línea cambiada, porque hoy la conciliación estrella puede dar verde sin mirar el warehouse.
2. **Cerrar la atomicidad de publicación frente a Thrift/Superset** (B-02): bloqueo externo durante `publicar + registrar` o publicación por generaciones con conmutación de catálogo, más la prueba CA4 literal de la spec (interrumpir, consultar por Thrift y por Superset, reintentar).
3. **Arreglar el reproceso del DAG y retirar los caminos destructivos de la documentación** (I-01, B-04): `params.lote` debe poder seleccionar un lote crudo existente sin re-extraer ni borrarlo, debe existir barrido de lotes pendientes, y `publicar_fixture` y `--lote auto` tienen que salir de guías y scripts operativos.
4. **Completar el paquete formal y la trazabilidad** (B-03, I-10): tags de Etapa 1 y de esta entrega, video enlazado, exportación de Superset, diagrama de arquitectura, matriz única E2/SCD2/CA → prueba → evidencia, ADR de EL y CR, y limpieza de las contradicciones de `ROADMAP`, `FEATURES`, `warehouse.md` y `contratos.md`.
5. **Endurecer la seguridad real y probarla sobre datos del pipeline** (I-03, I-04, I-05): privilegios por columna para `medicitas_etl`, roles/cuentas Superset generados desde las clínicas reales sin escritura sobre Chart/Dashboard, `ind_ultima_carga` por `identificador`, consolas en loopback y credenciales por defecto que hagan fallar el arranque.

## 7. Cierre

Lo que mejor sostiene al proyecto es también lo que hay que proteger: el camino normal funciona y está probado de punta a punta (CA2 en verde hoy, smoke 125/125, gate con integración). Lo que lo separa del nivel máximo no es más código de pipeline, sino que la evidencia diga la verdad sobre el objeto correcto: conciliar el warehouse y no el oráculo, bloquear a los lectores que la spec nombra, reprocesar sin destruir, y entregar el paquete formal completo. Hasta que B-01 y B-02 estén cerrados, cualquier afirmación de «CA4/CA6 cumplidos» debería leerse como parcial.

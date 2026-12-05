# Decisiones técnicas de la Etapa 2 (ADR)

Registro corto de las decisiones que costaron discusión. Cada una sigue la
misma plantilla; una decisión sin "qué nos haría cambiar" no está cerrada.
Los frentes se escriben por separado: Matías escribe el suyo; las secciones
de Elías y Cristian quedan con la plantilla y temas sugeridos, sin rellenar.

**Plantilla**

- **Escenario:** qué problema había que resolver.
- **Opciones:** alternativas reales consideradas.
- **Decisión:** la elegida.
- **Por qué esta:** la razón que manda.
- **Por qué no las otras:** costo concreto de cada alternativa.
- **Qué da / qué quita:** beneficio y precio aceptado.
- **Evidencia:** prueba, commit o documento que la respalda.
- **Qué nos haría cambiar:** condición que reabre la discusión.

## Frente MA — infraestructura, Airflow, Superset, seguridad

### MA-D1 · El layout del warehouse lo manda el DDL del Metastore

- **Escenario:** la fixture provisional vivía en `/data/warehouse/analitica/<tabla>`
  y el DDL de CR (E0-3) declara `/data/warehouse/<tabla>`. Dos verdades.
- **Opciones:** (a) cambiar el DDL a la ruta de la fixture; (b) adoptar la ruta
  del DDL y botar la fixture.
- **Decisión:** (b). El `LOCATION` del Metastore es el contrato; quien lee por
  nombre (`analitica.*`) no sabe ni le importa la ruta.
- **Por qué no la otra:** tocar el DDL movía el contrato E0-3 ya cerrado y
  probado por CR; la fixture era desechable por diseño.
- **Qué da / qué quita:** un solo layout y catálogo compartido; se pierde el
  trabajo de publicar la fixture en esa ruta (ya cumplió su función).
- **Evidencia:** `test_E2_7_catalogo_compartido_tras_reiniciar` (I-1, `87c550e`).
- **Qué nos haría cambiar:** que el Compose del docente fije otra ruta.

### MA-D2 · DROP de las tablas fixture antes de aplicar el DDL

- **Escenario:** el DDL usa `CREATE EXTERNAL TABLE IF NOT EXISTS`: sobre una
  tabla fixture ya registrada, no actualiza el `LOCATION` y todo parece bien.
- **Decisión:** borrar las tablas de la fixture antes del DDL; es fallo
  silencioso si no.
- **Evidencia:** corrida I-1; detalle en `docs/harness/LESSONS.md`.
- **Qué nos haría cambiar:** nada; es higiene de migración, no una elección.

### MA-D3 · Tarea `registrar` en el DAG, entre `publicar` y `verificar`

- **Escenario:** `publicar` mueve archivos Parquet; el Metastore no se entera
  y Superset seguiría viendo el estado anterior.
- **Opciones:** (a) registrar particiones una a una (`ADD PARTITION` con la
  lista del lote); (b) `registrar` con MSCK completo tras publicar.
- **Decisión:** (b). La línea JSON de `publicar` (E0-4) solo trae conteos, no
  la lista de particiones; inventar esa lista rompía el contrato.
- **Qué da / qué quita:** el DAG refleja cada corrida sin tocar E0-4; MSCK
  recorre todo `hecho_cita` en cada corrida (costo aceptado a esta escala).
- **Evidencia:** `test_E2_6_corrida_completa_concilia_y_publica` (I-2, `8cba692`).
- **Qué nos haría cambiar:** si MSCK se vuelve el cuello de botella medido
  (E2-12), se pide a CR la lista de particiones en la línea de contadores.

### MA-D4 · `HIVE_METASTORE_URI` explícita en `airflow` y `spark`

- **Escenario:** sin la variable, cada proceso Spark cae en un Derby local:
  un catálogo fantasma por contenedor, invisible para los demás.
- **Decisión:** fijar `thrift://hive-metastore:9083` en ambos servicios. El
  Derby queda solo cuando una prueba pide catálogo local y limpia la URI
  (`test_catalogo.py`).
- **Evidencia:** catálogo compartido tras reinicio (I-1); arreglo de precedencia
  en `29b7669`.
- **Qué nos haría cambiar:** nada previsto; es la forma estándar de Hive.

### MA-D5 · Fuera `params.hasta` del DAG

- **Escenario:** el parámetro existía en el DAG pero ningún CLI lo consumía:
  prometer una cota que no se aplica es peor que no ofrecerla.
- **Decisión:** retirarlo del DAG. El reproceso se acota con `lote`/`desde`, que
  sí llegan a los CLI. El CLI `extraer` **sí** acepta `--hasta` desde el
  2026-12-03 (commit `a1675aa`) para reprocesos manuales; el DAG no lo expone.
- **Evidencia:** `docs/etapa2/pipeline/airflow.md` (I-2);
  `docs/etapa2/pipeline/extraccion.md` §6.
- **Qué nos haría cambiar:** exponerlo en la UI del DAG si se pide; la cota ya
  existe y está probada en el CLI.

### MA-D6 · `validar` = `publicar --dry-run`, confirmado en código

- **Escenario:** la tarea podía ser una validación propia o el ensayo de
  publicación; duplicar reglas en dos sitios diverge.
- **Decisión:** reutilizar `--dry-run` (valida y devuelve `aplicadas=0` sin
  tocar el warehouse), confirmado leyendo `publicar.py`, no de memoria.
- **Evidencia:** I-2 (`8cba692`); `docs/etapa2/pipeline/airflow.md`.

### MA-D7 · `params.conciliar` (default `False`) en `verificar`

- **Escenario:** `verificar` concilia contra `control/esperado.json`, pero un
  lote real del OLTP no tiene esperado: o falla siempre o no concilia nunca.
- **Decisión:** conciliar solo si se pide; el lote real verifica integridad y
  `ultima_carga`, no valores del control.
- **Evidencia:** corrida B del DAG real (I-2), etapa `E2_DAG_REAL=1`.

### MA-D8 · Superset se ata a nombres `analitica.*`, nunca a archivos

- **Escenario:** al integrar el pipeline real había que decidir si los
  datasets se recreaban contra las nuevas rutas.
- **Decisión:** no tocar datasets: hablan HiveQL contra nombres del
  Metastore. Por eso I-3 fue revalidación y no reconstrucción.
- **Evidencia:** dashboard y RLS en verde sobre hechos del pipeline sin
  cambiar un dataset (I-3, `9df46ac`).
- **Qué nos haría cambiar:** un cambio de esquema E0-3; ahí sí se recrea.

### MA-D9 · Metastore: imagen oficial Hive 3.1.3 + Postgres 13 aparte

- **Escenario:** hacía falta un Metastore Thrift real y persistente; Derby
  embebido no sirve a varios procesos.
- **Opciones:** (a) imagen oficial `apache/hive:3.1.3` con `metastore-db`
  (Postgres 13, por el JDBC viejo de Hive); (b) build propio con JDK 17.
- **Decisión:** (a) para el Metastore; el JDK 17 vive en `spark-thrift`
  (PySpark 3.5.10), donde sí hacía falta.
- **Qué da / qué quita:** menos superficie propia que mantener; un servicio
  más en Compose y una versión de Postgres fijada por compatibilidad.
- **Evidencia:** `d326207`, `f5463d7`; `test_E2_11_metastore_*`.
- **Qué nos haría cambiar:** el Compose del docente, si trae su Metastore.

### MA-D10 · Superset con SQLite en volumen propio

- **Escenario:** Superset necesita su BD de aplicación (usuarios, RLS,
  dashboards); la del OLTP está prohibida (E2-9/E2-10) y montar otro
  Postgres era más pila para lo mismo.
- **Decisión:** SQLite en el volumen `mc_superset`, bootstrap idempotente al
  arrancar, conexión Hive `analitica` como única fuente.
- **Evidencia:** `3351487`; `test_E2_11_superset_bootstrap_*`.
- **Qué nos haría cambiar:** uso concurrente real de varios editores.

### MA-D11 · Caché de Superset apagada: la RLS no la separa por clínica

- **Escenario:** la caché de resultados no distingue el filtro RLS por
  clínica: una clínica podría recibir el gráfico cacheado de otra.
- **Decisión:** caché desactivada. La seguridad (E2-10) manda sobre el
  rendimiento, y a esta escala el costo no se nota.
- **Evidencia:** `5389d85`; `test_E2_10_*` (incluye intento vía caché).
- **Qué nos haría cambiar:** una versión de Superset con caché consciente
  de RLS, verificada con las mismas pruebas.

### MA-D12 · Dashboard por script ORM, no por zip exportado

- **Escenario:** versionar el tablero: importar un `.zip` exportado o
  crearlo con un script contra la API ORM de Superset.
- **Decisión:** script `crear_dashboard.py` idempotente: se lee, se revisa
  en diff y corre en el bootstrap; el zip es binario opaco en git.
- **Evidencia:** `5874699`; `docs/etapa2/superset/superset.md`.
- **Qué nos haría cambiar:** que el script deje de ser idempotente.

### MA-D13 · Fixture provisional para no esperar a CR (deuda aceptada y pagada)

- **Escenario:** MA-5/MA-7 (dashboard, RLS) no podían esperar a que CR
  publicara hechos reales; sin datos no hay tablero que validar.
- **Decisión:** publicar el control como fixture y construir contra ella,
  atando todo a nombres (MA-D8) para que el cambio a hechos reales fuera
  revalidar, no rehacer. Hoy la fixture solo alimenta su propia prueba.
- **Evidencia:** `e6ef1c1` (fixture), `9df46ac` (revalidación sin tocar datasets).

### MA-D14 · El DAG no pasa `--lote` salvo que se pida

- **Escenario:** `--lote auto` literal creaba un id fijo que `publicar`
  aplica una sola vez: la segunda corrida "funcionaba" sin publicar nada.
- **Decisión:** sin `params.lote`, cada corrida genera su id; el parámetro
  queda para reproceso explícito.
- **Evidencia:** I-2; lección en `docs/harness/LESSONS.md`.

### MA-D15 · El arranque despausa el DAG

- **Escenario:** Airflow crea los DAG en pausa: la pila "sana" no corría
  nada y la primera corrida real nunca había ocurrido.
- **Decisión:** `airflow dags unpause` en el arranque + healthcheck en
  Compose, para que "arriba" signifique "listo para disparar".
- **Evidencia:** corrida B y CA2 por la API de Airflow (I-2/I-4).

### MA-D16 · Hallazgos que quedaron como regla

- stdout de los CLI es **una** línea JSON (E0-4): nada de barras de progreso
  de Spark (`spark.ui.showConsoleProgress=false`, `d6832f3`); ensuciaba el XCom.
- El lote se ajusta a `esquema.schema_spark` (E0-1) al escribirse: JDBC daba
  `int` donde el contrato dice `bigint` y transformación rechazaba el lote
  real (`9ced2b3`, archivo de Elías; le corresponde revisarlo).
- Ejecutar sin subagentes por defecto: la lección de costo está en
  `docs/harness/LESSONS.md` (`30a6987`).

### MA-D17 · Pausar Thrift durante publicar+registrar (B-02)

- **Escenario:** `estado_publicacion` barre los datasets de Superset, pero
  Thrift directo y SQL Lab del admin leen las tablas físicas a mitad de
  publicación (mezcla posible).
- **Opciones:** (a) publicación por generación con conmutación de catálogo;
  (b) revocar SELECT en Hive durante la ventana; (c) detener `spark-thrift`
  alrededor de `publicar`+`registrar`.
- **Decisión:** (c). Tareas `cerrar_lectura` / `abrir_lectura` en el DAG;
  `abrir_lectura` usa `trigger_rule=all_done` para reabrir aunque falle la
  publicación. Requiere el socket Docker montado en `airflow`; sin él o con
  `ETL_PAUSAR_THRIFT=0` la tarea se omite (la barrera de datasets sigue). En
  Fedora con SELinux el servicio usa `security_opt: label=disable`, porque el
  socket montado da `EACCES` con el confinamiento MCS del contenedor.
- **Por qué no las otras:** (a) es un rediseño del warehouse; (b) no es
  trivial en Hive externo y no cierra SQL Lab.
- **Qué da / qué quita:** ventana corta sin lectura externa; Superset puede
  verse caído unos segundos por corrida; Airflow gana acceso al socket.
- **Evidencia:** `lectura_externa.py`, `test_dag.py`, `test_lectura_externa.py`
  (`37438d2`).
- **Qué nos haría cambiar:** Compose del docente sin socket, o un Thrift
  compartido que no se pueda detener por corrida.

### MA-D18 · Fail-closed con claves de ejemplo (I-05)

- **Escenario:** Airflow/Superset arrancaban con `admin`/`admin` aunque las
  consolas ya estaban en loopback.
- **Decisión:** si la clave es `admin` y `PERMITIR_CLAVES_EJEMPLO` no es `1`,
  el bootstrap/arranque aborta. El laboratorio lo declara en `.env` (y los
  scripts de prueba lo fijan).
- **Evidencia:** `bootstrap.sh`, `docker-compose.yml`,
  `ClavesEjemploRechazadas` (`faad4b4`).
- **Qué nos haría cambiar:** un despliegue real con IdP externo (sin admin
  local).

### MA-D19 · `verificar` exige `--warehouse` (m-02)

- **Escenario:** el CLI de producción importaba `publicar_control`/oráculo
  de pruebas y podía conciliar vistas temporales en vez del warehouse.
- **Decisión:** sin `--warehouse` responde error E0-4; el oráculo solo vive
  en la suite. Conciliar el control = publicarlo por el pipeline (o
  `publicar_fixture` bajo bandera) y verificar contra el warehouse.
- **Evidencia:** `verificar.py`, `VerificadorCli` (`94f77b7`).

### MA-D20 · Schedule y reintento por el scheduler (sin esperar 24 h) (R3)

- **Escenario:** R3 Excelente pide ejecución programada y falla con reintento
  observados. Esperar el disparo `@daily` de pared no cabe en la suite.
- **Opciones:** (a) avanzar el reloj del host; (b) DAG de demo; (c)
  `create_dagrun(run_type=scheduled)` a mano; (d) vencer `next_dagrun` en
  `DagModel` y dejar que el scheduler cree el `scheduled__*`.
- **Decisión:** (d) + fail-once en `verificar`. La prueba
  `test_E2_6_corrida_programada_reintenta_tras_falla` (`E2_AIRFLOW_R3=1`)
  arma un intervalo ya vencido; el scheduler genera el run_id `scheduled__…`
  con `external_trigger=0`; el mismo proceso marca el upstream en `success`
  (no re-extrae) y el marker
  `/data/warehouse/_estado/e2_airflow_fail_once` fuerza un retry
  (`try_number>=2`). `retry_delay=10s` para observarlo en la suite.
- **Por qué no las otras:** (a) rompe marcas del OLTP; (b) el enunciado pide
  el DAG del proyecto; (c) no ejercita el reloj del scheduler.
- **Qué da / qué quita:** evidencia del scheduler real sin 24 h de pared;
  el intervalo se adelanta en metadatos, no se mueve el clock del SO.
- **Evidencia:** `etl_medicitas.py`, `test_dag.py`,
  `test_E2_6_corrida_programada_reintenta_tras_falla`.

## Frente EL — extracción (Elías)

### EL-D1 · Corte por keyset `(actualizadoEn, id)`, no por marca sola

- **Escenario:** reprogramar crea original e hija con la misma marca; un corte
  por `actualizadoEn` perdía una de las dos.
- **Decisión:** ventana semiabierta por tupla, orden y desempate explícitos;
  el tope se toma con `clock_timestamp()` dentro de `LOCK SHARE`.
- **Evidencia:** `TestE2_2_ConfirmacionTardiaQuedaPorDebajoDelMaximo`,
  `test_E2_2_*`.

### EL-D2 · Lote por directorio y manifiesto último

- **Escenario:** un fallo a mitad de escritura no debe parecer un lote válido.
- **Decisión:** Parquet primero, hash y manifiesto al final con `os.replace`;
  el resto del pipeline solo ve `estado=completo` verificado. Un lote completo
  no se reescribe sin `--rehacer`.
- **Evidencia:** `manifiesto.py`, `test_E2_3_*`.

### EL-D3 · Punto de control separado del estado de aplicación

- **Escenario:** avanzar el cursor antes de publicar pierde datos si el
  warehouse falla; retroceder el cursor duplica trabajo.
- **Decisión:** el extractor avanza solo tras validar el lote; el estado de
  aplicación vive en `_estado/lotes_aplicados.jsonl` (CR-7). Releer es seguro
  porque el dedup absorbe.
- **Evidencia:** `extraer.py`, `punto.py`, `test_E2_2_reintento_*`.

### EL-D4 · Medicion con dos variantes y calentamiento

- **Escenario:** comparar dos SQL sin controlar caché ni orden sesga el
  resultado.
- **Decisión:** 5M de hechos deterministas (semilla explícita), una corrida de
  calentamiento y 5 alternadas; se exige mismo resultado antes de publicar
  tiempos.
- **Evidencia:** `benchmark.py`, `docs/etapa2/rendimiento/informe.md`.

## Frente CR — Spark, warehouse y SCD2 (Cristian)

### CR-D1 · Dedup por `version` contra el hecho ya publicado

- **Escenario:** un lote repetido o una versión atrasada no puede revertir el
  estado ni duplicar la cita.
- **Decisión:** `max(version)` dentro del lote y comparación con
  `version_aplicada` del warehouse; conflicto si dos contenidos reclaman la
  misma versión.
- **Evidencia:** `dedup.py`, `test_E2_5_*`, `test_E2_3_lote_repetido_no_duplica`.

### CR-D2 · Publicación por partición con staging y rename

- **Escenario:** reescribir Parquet en sitio deja particiones a medias.
- **Decisión:** cada partición afectada se arma completa en
  `_publicacion/<id>`, se valida y se sustituye con rename + respaldo
  recuperable; las ajenas no se tocan.
- **Evidencia:** `staging.py`, `test_E2_8_*`.

### CR-D3 · Barrera `estado_publicacion` para Superset

- **Escenario:** el aviso `publicacion.pendiente.json` no lo ven Thrift ni
  Superset; podían leer dimensiones nuevas con hechos viejos.
- **Decisión:** CR-7 escribe `pendiente` antes de mutar y `completo` al final;
  los datasets virtuales del tablero solo devuelven filas con
  `estado='completo'` (una publicación interrumpida los deja vacíos). Las
  tablas físicas las cierra MA-D17 pausando Thrift durante la ventana; el
  admin de Superset deja de verlas mientras el servicio está abajo.
- **Evidencia:** `staging.aplicar_estado_publicacion`,
  `test_E2_8_publicacion_interrumpida_*`, MA-D17.

### CR-D4 · SCD2 por instante de negocio `creado_en`

- **Escenario:** la especialidad del profesional cambia; una cita debe quedar
  asociada a la versión vigente cuando se creó, no a la actual.
- **Decisión:** vigencias `[vigente_desde, vigente_hasta)`, una actual por
  `(clinica, profesional)` y SK por versión; corregir hacia atrás no se
  soporta (límite declarado).
- **Evidencia:** `scd2.py`, `test_SCD2_*`, `docs/etapa2/pipeline/scd2.md`.

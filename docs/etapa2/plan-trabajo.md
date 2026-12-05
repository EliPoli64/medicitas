# Plan de trabajo — Etapa 2 (OLAP)

Reparto de E2-1…E2-12, SCD2 y CA1…CA8 entre Elías, Matías y Cristian. El
documento fija **qué se hace, dónde vive cada archivo y cómo se comprueba**, sin
fechas: las unidades se ordenan solo por dependencia. Enunciado:
[`enunciado.md`](enunciado.md). Estado general: [`ROADMAP`](../harness/ROADMAP.md#5-etapa-2-olap).

## 0. Protocolo para agentes

1. **Una unidad por sesión.** Toma el ID (`EL-3`, `CR-7`, `MA-2`…), lee su bloque
   y solo los archivos que lista. No leas el repositorio entero.
2. **No cambies un contrato `E0-x` sin acuerdo de los tres**; si el contrato está
   mal, se corrige en `docs/etapa2/contratos.md` y se avisa, no se improvisa en
   el código.
3. **No toques rutas de otro dueño** (§2). Si necesitas algo de otro frente,
   pide el cambio o usa el sustituto indicado en §5.
4. **Antes de dar una unidad por hecha**, corre su prueba (`Prueba`) y el gate.
   Una unidad sin prueba no está hecha (§7).
5. **El oráculo es intocable**: `etapa2/tests/oraculo.py`, `etapa2/control/*` y
   `esperado.json` no se editan para que una prueba pase (§9, INV-7).
6. **Commit** al cerrar la unidad, Conventional Commits con prefijo de área:
   `feat(etapa2/extraccion): lote con manifiesto atómico`.

## 1. Reparto

| Frente | Persona | Requisitos | Criterios de rúbrica |
|--------|---------|------------|----------------------|
| A — Origen e ingesta | **Elías** | E2-1, E2-2, E2-3, E2-12 | R1 (12) + R6 (5) |
| B — Spark, warehouse, SCD2 | **Cristian** | E2-4, E2-5, E2-7, E2-8, SCD2 | R2 (15) + R4 modelo/publicación + R7 (5) |
| C — Airflow, Superset, seguridad | **Matías** | E2-6, E2-9, E2-10, E2-11 | R3 (11) + R4 indicadores/dashboard + R5 (7) + R9 |

R8 (defensa) es individual: los tres deben recorrer un registro de la API al
indicador. Cada unidad deja su tramo documentado para que el otro pueda
explicarlo.

## 2. Contratos congelados (etapa E0)

Se cierran **antes** de escribir código; son la única interfaz entre frentes.
Viven en `docs/etapa2/contratos.md` con un ejemplo real de cada uno.

| ID | Contrato | Dueño | Archivo que lo materializa |
|----|----------|-------|-----------------------------|
| E0-1 | Esquema de extracción (columnas y tipos, §2.1) | Elías | `etapa2/jobs/comun/esquema.py` |
| E0-2 | Lote crudo y manifiesto (§2.2) | Elías | `etapa2/jobs/comun/manifiesto.py` |
| E0-3 | Estrella, nombres y particiones (§2.3) | Cristian | `etapa2/ddl/01_metastore.sql` |
| E0-4 | CLI de los jobs y línea de contadores (§2.4) | Cristian | `etapa2/jobs/comun/salida.py` + `main()` de cada job |
| E0-5 | Servicios, volúmenes, variables `ETL_*` y puertos (§2.5) | Matías | `docker-compose.yml`, `.env.example` |
| E0-6 | Rol SQL `medicitas_etl` de solo lectura | Elías | `db/migrations/09_rol_etl.sql` |

### 2.1 Esquema de extracción (E0-1)

Lista explícita de columnas: **nunca `SELECT *`**. Fuera del lote por E2-10:
`pacienteId`, `canceladaPorUsuarioId`, `motivoCancelacion`, y todo `Usuario`,
`NotaClinica`, `ContactoPaciente`.

| Fuente | Columnas | Nota |
|--------|----------|------|
| `Cita` (incremental) | `id, clinicaId, profesionalId, servicioId, creadoEn, inicio, fin, estado, citaOrigenId, version, actualizadoEn` | `version` la agrega E0-1 (migración 08) y es la base del dedup |
| `Profesional` (snapshot) | `id, clinicaId, especialidadId, activo, actualizadoEn` + `Especialidad.nombre` | Base del SCD2 |
| `Clinica` (snapshot) | `id, identificador, nombre, zonaHoraria` | Dimensión |
| `Servicio` (snapshot) | `id, clinicaId, nombre, duracionMinutos, especialidadId` | Dimensión |

Nombres en el lote en `snake_case` (`cita_id`, `clinica_id`, `creado_en`,
`version`, `cita_origen_id`), como en `etapa2/control/*.csv`: el lote real y el
de control son intercambiables.

### 2.2 Lote y manifiesto (E0-2)

```
$ETL_RAW_DIR/lotes/<loteId>/          # loteId = 20261130T100000Z-<corte-desde>
├── citas.parquet
├── profesionales.parquet
├── clinicas.parquet
├── servicios.parquet
└── _MANIFEST.json                    # se escribe ÚLTIMO, con rename atómico
```

```json
{
  "loteId": "20261130T100000Z-c05",
  "esquema": 1,
  "corteDesde": {"actualizadoEn": "2026-11-29T23:00:00Z", "citaId": "c05"},
  "corteHasta": {"actualizadoEn": "2026-11-30T10:00:00Z", "citaId": "c13"},
  "filas": {"citas": 27, "profesionales": 4, "clinicas": 3, "servicios": 6},
  "sha256": {"citas.parquet": "…"},
  "estado": "completo",
  "creadoEn": "2026-11-30T10:00:03Z"
}
```

**Lote listo** = directorio con manifiesto `estado == "completo"`, `filas` y
`sha256` verificados. Cualquier otra cosa no existe para el ETL.

### 2.3 Estrella y catálogo (E0-3)

| Objeto Hive | Grano | Columnas clave | Partición |
|---|---|---|---|
| `analitica.hecho_cita` | una fila por cita | `cita_sk`, `cita_id`, `clinica_id`, `clinica_sk`, `profesional_sk`, `servicio_sk`, `fecha_creacion_sk`, `fecha_atencion_sk`, `cita_origen_id`, `estado`, `version_aplicada`, `creado_en`, `inicio`, `fin`, `duracion_minutos`, `horas_anticipacion` | `anio/mes` de `inicio` en `America/Costa_Rica` |
| `analitica.dim_fecha` | un día | `fecha_sk`, `fecha`, `anio`, `mes`, `trimestre`, `dia_semana`, `es_fin_semana` | — |
| `analitica.dim_clinica` | una clínica | `clinica_sk`, `clinica_id`, `identificador`, `nombre` | — |
| `analitica.dim_servicio` | un servicio | `servicio_sk`, `servicio_id`, `clinica_id`, `nombre`, `duracion_minutos`, `especialidad` | — |
| `analitica.dim_profesional` | una versión de profesional | `profesional_sk`, `profesional_id`, `clinica_id`, `especialidad`, `vigente_desde`, `vigente_hasta`, `es_actual` | — |
| `analitica.ultima_carga` | última publicación | `lote_id`, `completado_en`, `leidas`, `validas`, `rechazadas`, `aplicadas` | — |

Claves sustitutas **deterministas**: `sha2(concat(clinica_id,'|',id),256)`
truncado a 16 hex. Sobreviven a reconstrucciones completas.
`fecha_creacion_sk` y `fecha_atencion_sk` son dos roles de `dim_fecha`.

Estado operativo (no expuesto a Superset), en `$ETL_WAREHOUSE_DIR/_estado/`:
`punto_control.json` (extractor), `lotes_aplicados.jsonl`, `publicacion.jsonl`,
`cuarentena/<loteId>.parquet` y `generacion.json` (puntero de generación visible).

### 2.4 CLI de los jobs (E0-4)

```bash
python -m jobs.extraccion.extraer   --lote <id|auto> [--desde <iso>]
python -m jobs.transformacion.procesar --lote <id>
python -m jobs.publicacion.publicar --lote <id> [--dry-run]
python -m jobs.indicadores.verificar --esperado etapa2/control/esperado.json
```

Salida: **una línea JSON** en stdout (Airflow la lee y la registra):

```json
{"unidad":"publicacion","lote":"20261130T100000Z-c05","leidas":27,"validas":23,
 "rechazadas":4,"aplicadas":13,"particiones":3,"estado":"ok","detalle":""}
```

Códigos de salida: `0` ok · `2` rechazo de validación (nada aplicado, estado
consistente) · `3` error de infraestructura. Nunca `0` con el trabajo a medias.

### 2.5 Infraestructura (E0-5)

Servicios añadidos al Compose existente: `spark-master` (local), `hive-metastore`
(metadatos en un Postgres propio), `spark-thrift` (HiveServer2 sobre Spark) y
`superset`. Volúmenes nombrados: `mc_raw`, `mc_warehouse`, `mc_metastore`,
`mc_superset`. Variables en `.env.example`: `ETL_DB_HOST/PORT/NAME/USER/PASSWORD`,
`ETL_RAW_DIR`, `ETL_WAREHOUSE_DIR`, `SUPERSET_SECRET_KEY`, `THRIFT_PORT`,
`SUPERSET_PORT`. Sin secretos reales en el repositorio.

## 3. Estructura de código

Rutas relativas a `etapa2/`. **El dueño de cada carpeta es el único que la
edita**; `comun/` y `control/` son de los tres.

```
etapa2/
├── README.md                 # MA · comandos: up, carga inicial, DAG, pruebas, limpieza
├── control/                  # común · CONGELADO (datos + esperado.json)
├── tests/
│   ├── oraculo.py            # común · CONGELADO (esperado independiente)
│   ├── test_control.py       # común · ya existe
│   ├── test_extraccion.py    # EL
│   ├── test_transformacion.py# CR
│   ├── test_publicacion.py   # CR
│   ├── test_indicadores.py   # MA
│   └── test_aislamiento.py   # MA
├── jobs/
│   ├── comun/                # común, cambios con acuerdo
│   │   ├── esquema.py        # StructType por fuente + columnas prohibidas
│   │   ├── manifiesto.py     # crear/leer/validar lote
│   │   ├── volumenes.py      # rutas raw/, warehouse/, _estado/
│   │   ├── spark.py          # JDBC al OLTP + SparkSession (UTC)
│   │   └── salida.py         # línea JSON de contadores + códigos de salida
│   ├── extraccion/           # EL
│   │   ├── extraer.py        # main()
│   │   ├── corte.py          # ventana, cursor (actualizadoEn, id)
│   │   ├── candado.py        # LOCK SHARE sobre "Cita" + corte superior
│   │   ├── punto.py          # punto_control.json (no retrocede)
│   │   └── lote.py           # escritura del lote + manifiesto
│   ├── transformacion/       # CR
│   │   ├── procesar.py       # orquesta: leer → validar → dedup → dims → hechos
│   │   ├── validacion.py     # esquema, tipos, motivos de rechazo
│   │   ├── dedup.py          # última versión por cita, entre ejecuciones
│   │   ├── dimensiones.py    # dim_fecha/clinica/servicio/profesional
│   │   ├── scd2.py           # vigencias de profesional
│   │   └── particiones.py    # partición destino, cambio de partición
│   ├── publicacion/          # CR
│   │   ├── publicar.py       # main(), staging → visible
│   │   ├── staging.py        # reescritura de partición afectada
│   │   └── registro.py       # lotes_aplicados, publicacion, ultima_carga
│   └── indicadores/          # MA
│       ├── consultas/{a,b,c,d}.sql
│       └── verificar.py      # ejecuta las 4 y compara con esperado.json
├── ddl/
│   ├── 01_metastore.sql      # CR · CREATE DATABASE/TABLE ... STORED AS PARQUET
│   └── 02_particiones.sql    # CR · MSCK/ALTER ADD PARTITION de las publicadas
├── airflow/                  # MA
│   └── dags/etl_medicitas.py
└── superset/                 # MA
    ├── bootstrap.sh          # init + import de assets + roles
    ├── assets/               # export zip versionado (datasets, charts, dashboard)
    └── rls/                  # roles y reglas por clínica
```

Fuera de `etapa2/`: Elías toca `db/migrations/08_version_cita.sql`,
`db/migrations/09_rol_etl.sql` y añade pruebas en
`api/internal/platform/postgres/origen_etl_integration_test.go`. Matías es el
único que toca `docker-compose.yml`, `.env.example`, `scripts/etapa2-*` y el
`README` raíz.

### Convenciones de código

- Python 3.11 + PySpark (versión fijada por el Compose base). Sin pandas ni
  bucles Python para la transformación principal.
- Lógica en **funciones puras** (DataFrame → DataFrame) y `main()` delgado; cada
  función lleva docstring con la línea `Req: E2-5`.
- Módulos de `jobs/` leen rutas y credenciales solo de `comun/volumenes.py` y del
  entorno; nada hardcodeado.
- Tests con `unittest` (sin dependencias nuevas), nombre `test_E2_<n>_<qué>`.
- SQL: un archivo por indicador, cabecera con la fórmula de la spec y las
  clínicas/periodos como parámetros, no literales.
- Nada de `UPDATE`/`MERGE` sobre Parquet: se reescribe la partición completa en
  staging (E2-8).

## 4. Unidades de trabajo

Cada bloque se cierra con: código + prueba + doc + gate (§7). «Hecho» es
observable, no una impresión.

### 4.1 Elías — origen e ingesta (EL)

**EL-1 · Versión monotónica por cita** · Req E2-1
- Archivos: `db/migrations/08_version_cita.sql`, prueba en `origen_etl_integration_test.go`.
- Pasos: `ALTER TABLE "Cita" ADD "version" bigint NOT NULL DEFAULT 1`; en el
  `UPDATE` de `app."prepararCita"` añadir `NEW."version" := OLD."version" + 1;`
  (misma transacción, sin trigger nuevo). No tocar la inmutabilidad de campos.
- Prueba: `TestE2_1_VersionAvanzaConCadaCambio` (reservar → cancelar → finalizar);
  una fila antigua nunca tiene versión mayor que la actual.
- Doc: `extraccion.md` §versión.

**EL-2 · Rol `medicitas_etl`** · Req E2-1, E2-10
- Archivos: `db/migrations/09_rol_etl.sql`.
- Pasos: rol `LOGIN` con contraseña de entorno, `NOINHERIT`; `SELECT` explícito
  solo en `"Cita", "Clinica", "Profesional", "Servicio", "Especialidad"`;
  `BYPASSRLS` justificado (el extractor lee todas las clínicas; el aislamiento se
  impone en Superset). Sin `EXECUTE` sobre funciones ni acceso a `NotaClinica`,
  `Paciente`, `ContactoPaciente`, `Usuario`, `Auditoria`.
- Prueba: `TestE2_10_RolEtlNoLeeNotasNiPacientes` (consulta falla con 42501).

**EL-3 · Extractor por lotes** · Req E2-2, E2-3
- Archivos: `jobs/extraccion/{extraer,corte,lote}.py`, `jobs/comun/*`.
- Pasos: `BEGIN; LOCK TABLE "Cita" IN SHARE MODE;` → leer ventana
  `(actualizadoEn, id) > corteDesde AND (actualizadoEn, id) <= corteHasta`,
  orden `(actualizadoEn, id)` (desempate explícito) → escribir los cuatro
  Parquet → calcular `sha256` → escribir `_MANIFEST.json` en temporal y `os.replace`
  → `COMMIT`. Ventana acotada por tiempo máximo; si se corta, se escribe lote
  parcial con `estado="incompleto"` y **no** se avanza el punto de control.
- Prueba: `test_extraccion.py` — lote reproducible contra `control/`, manifiesto
  siempre último, lote incompleto invisible para la transformación.
- Doc: `extraccion.md`.

**EL-4 · Punto de control y reintento** · Req E2-2, E2-3
- Archivos: `jobs/extraccion/extraer.py`, `_estado/punto_control.json`.
- Pasos: avanzar el punto de control **solo** tras validar el lote; al reintentar
  desde el último punto seguro se admite releer (el dedup de B lo absorbe), nunca
  perder. El punto de control de extracción y el estado de aplicación son
  archivos distintos (el segundo es de B).
- Prueba: `test_E2_2_reintento_relee_sin_perder` y
  `test_E2_3_archivo_incompleto_no_avanza`.

**EL-5 · Cuenta de datos sintéticos** · Req E2-10, §4 de la spec
- Archivos: `scripts/etapa2-datos.sh` (coordinado con MA-1).
- Pasos: envoltorio sobre el seed existente que garantiza ≥3 clínicas, varias
  especialidades y periodos; sin PII.

**EL-6 · Regresión de Etapa 1** · Req CA8
- Pasos: `./scripts/gate.sh` y `./scripts/e2e-smoke.sh` verdes con la pila de
  Etapa 2 arriba; documentar en `docs/harness/TESTING.md` lo que ahora cubre.

**EL-7 · Optimización medida** · Req E2-12
- Archivos: `scripts/etapa2-bench.sh`, `docs/etapa2/rendimiento/informe.md`.
- Pasos: elegir una consulta de `jobs/indicadores/` o un job de B; registrar plan
  (`EXPLAIN`/Spark UI), dos variantes con datos, hardware y caché constantes,
  ≥3 corridas por variante, verificar mismo resultado, separar calentamiento y
  reportar dispersión.
- Hecho: tabla de tiempos cruda en el informe y script reproducible.

### 4.2 Cristian — Spark, warehouse y SCD2 (CR)

**CR-1 · Validación y cuarentena** · Req E2-5, CA5
- Archivos: `jobs/transformacion/validacion.py`, `_estado/cuarentena/<loteId>.parquet`.
- Motivos cerrados, idénticos a `esperado.json`: `estado_invalido`,
  `clinica_vacia`, `inicio_nulo`, `profesional_inexistente` (+ `servicio_inexistente`,
  `fecha_invalida`). Rechazo = fila en cuarentena con `motivo` y el registro
  original; nunca descarte silencioso.
- Prueba: `test_E2_5_rechazos_con_su_motivo` contra el control.

**CR-2 · Dedup y versiones entre ejecuciones** · Req E2-5, CA3
- Archivos: `jobs/transformacion/dedup.py`.
- Pasos: por `(clinica_id, cita_id)` quedarse con `max(version)`; descartar
  duplicado exacto (contarlo); descartar versión ≤ `version_aplicada` en el
  warehouse (obsoleta). Funciona leyendo el hecho ya publicado, no solo dentro
  del DataFrame del lote.
- Prueba: `test_E2_5_version_atrasada_no_revierte_el_estado`,
  `test_E2_3_lote_repetido_no_duplica`.

**CR-3 · Dimensiones** · Req E2-7
- Archivos: `jobs/transformacion/dimensiones.py`.
- `dim_fecha` generada (2024–2027, TZ Costa Rica); clínica y servicio completas
  desde el snapshot del lote; `profesional` delega en CR-4. Claves estables
  (E0-3).
- Prueba: `test_E2_7_claves_estables_entre_reconstrucciones`.

**CR-4 · SCD2 de profesional** · Req SCD2 (R7)
- Archivos: `jobs/transformacion/scd2.py`.
- Instante de negocio: `creado_en` de la cita. Versiones `[vigente_desde,
  vigente_hasta)` sin solape, `es_actual`, una sola vigente por
  `(clinica_id, profesional_id)`; reconstrucción completa sin cambiar
  `profesional_sk`; repetir el mismo cambio no crea versión.
- Prueba: las cuatro `test_SCD2_*` de `test_control.py` con salida de Spark.
- Doc: `scd2.md` con el límite (corrección retroactiva no soportada).

**CR-5 · Hechos** · Req E2-7, E2-8
- Archivos: `jobs/transformacion/particiones.py`.
- Pasos: un hecho por cita, `version_aplicada`, `horas_anticipacion` =
  (`inicio − creado_en`) en horas, `cita_origen_id` conservado; partición
  `anio/mes` de `inicio`; si la partición cambia, se marcan origen y destino.
- Prueba: `test_E2_8_un_hecho_por_cita_con_su_ultimo_estado`,
  `test_E2_8_reprogramar_conserva_la_original`.

**CR-6 · Carga histórica contra incremental** · Req E2-4
- Pasos: la histórica se extrae con corte y se aplica como un lote más; un
  registro presente en ambas cargas queda una vez (mismo dedup). Documentar el
  corte e invocar la ventana de EL-3, sin lógica duplicada.
- Prueba: `test_E2_4_historica_mas_incremental_sin_huecos_ni_duplicados`.

**CR-7 · Publicación recuperable** · Req E2-8, CA4
- Archivos: `jobs/publicacion/{publicar,staging,registro}.py`,
  `_estado/publicacion.jsonl`, `_estado/generacion.json`.
- Pasos: escribir la partición nueva en `staging/` → validar (filas, esquema,
  claves, referencias a dims) → registrar `pendiente` → mover a `warehouse/` y
  registrar `completa` → actualizar `generacion.json` → `ultima_carga`. Mientras
  haya pendientes, `analitica.ultima_carga` marca la capa como bloqueada y las
  consultas (dashboard y CLI) fallan con un mensaje explícito, no con datos
  parciales. Si el proceso muere, al reintentar se retoma desde el registro.
- Prueba: `test_E2_8_publicacion_interrumpida_no_sirve_parciales`,
  `test_E2_8_filas_ajenas_al_lote_sobreviven`.
- Doc: `warehouse.md` §publicación y §recuperación.

**CR-8 · DDL del catálogo** · Req E2-7, CA1
- Archivos: `ddl/01_metastore.sql`, `ddl/02_particiones.sql`.
- Tablas `EXTERNAL ... STORED AS PARQUET LOCATION` sobre `$ETL_WAREHOUSE_DIR`;
  `MSCK REPAIR`/`ALTER TABLE ADD PARTITION` idempotentes tras publicar; consulta
  por nombre en sesión nueva sin vistas temporales.
- Prueba: `test_E2_7_consulta_en_sesion_nueva_tras_reiniciar`.

### 4.3 Matías — Airflow, Superset y seguridad (MA)

**MA-1 · Compose único** · Req E2-11, CA1
- Archivos: `docker-compose.yml`, `.env.example`, `scripts/etapa2-up.sh`.
- Spark, Metastore, Thrift y Superset con volúmenes nombrados, healthchecks y
  `depends_on`; un solo `docker compose up --build -d` deja todo configurado y
  el OLTP de Etapa 1 sigue funcionando. Declarar versiones, puertos y recursos
  medidos en el README.
- Prueba: `scripts/etapa2-up.sh` desde clon limpio (`down -v`).

**MA-2 · Arranque de Superset** · Req E2-11
- Archivos: `etapa2/superset/bootstrap.sh`, `etapa2/superset/rls/`.
- `superset db upgrade`, admin desde entorno, import del zip de `assets/`,
  roles y RLS; idempotente al reiniciar. Sin clics manuales.

**MA-3 · Cuatro indicadores en Spark SQL** · Req E2-9
- Archivos: `etapa2/jobs/indicadores/consultas/{a,b,c,d}.sql`.
- Cada consulta: filtros `clinica_id` y mes de `inicio`; desglose por
  profesional y por servicio; `NULL` donde el denominador es 0 (nunca 0).
  Fórmulas exactas de la spec (b: ausentes/(atendidas+ausentes); c:
  canceladas/(reservadas+atendidas+ausentes+canceladas) sin reprogramadas; d:
  promedio de horas, sin reprogramadas).
- Prueba: `test_indicadores.py` comparando con `esperado.json`.

**MA-4 · Verificador de conciliación** · Req E2-9, CA6
- Archivos: `etapa2/jobs/indicadores/verificar.py`.
- Ejecuta las cuatro consultas por clínica/mes, compara con `esperado.json`
  (incluye periodos vacíos y sin dato) y devuelve `0/2` según E0-4.

**MA-5 · Dashboard** · Req E2-9, CA6
- Archivos: export de `etapa2/superset/assets/` (4 gráficos, filtros, tarjeta de
  última carga).
- Títulos, unidades y filtros comprensibles; el dashboard refleja el último lote
  publicado. Documentar la invalidación de la caché de Superset y probarla.

**MA-6 · DAG** · Req E2-6, CA2, CA4
- Archivos: `etapa2/airflow/dags/etl_medicitas.py`.
- Tareas: `extraer` → `transformar` → `validar` → `publicar` (+ `verificar`),
  cada una `BashOperator` sobre el CLI E0-4 y con `do_xcom_push` de los
  contadores. `retries=2`, `max_active_runs=1`, `params={"lote": null,
  "desde": null, "hasta": null}` para ejecución programada y reproceso sin
  editar código. Un fallo no debe dejar dependientes en éxito.
- Prueba: `test_dag.py`/manual documentado: falla forzada, reintento y
  reproceso de un periodo.

**MA-7 · Aislamiento en Superset** · Req E2-10, CA7
- Archivos: `etapa2/superset/rls/*.json`, `etapa2/tests/test_aislamiento.py`.
- Roles por clínica con RLS sobre **todos** los datasets expuestos; sin SQL Lab,
  sin edición de datasets/RLS/conexiones; sin acceso al volumen ni al Metastore.
  Probar gráfico, consulta de dataset, parámetros manipulados y caché.
- Hecho: una cuenta de clínica no obtiene datos de otra por ninguna de esas vías.

**MA-8 · Documentación de operación** · Req E2-11, R9
- `docs/etapa2/guia.md` (comandos: up, datos, carga inicial, DAG, pruebas,
  limpieza), `docs/etapa2/{airflow,superset,seguridad}.md` y
  `docs/etapa2/matriz-requisito-prueba.md`.
- También el video y la declaración de IA; los tres aparecen y explican su tramo.

## 5. Dependencias

| Unidad | Depende de | Si el otro frente no está listo |
|---|---|---|
| EL-3, EL-4 | EL-1, E0-1, E0-2 | — |
| CR-1…CR-5 | E0-3, `etapa2/control` | trabajar con el control como lote 0 |
| CR-6, CR-7 | CR-1…CR-5, EL-3 (lote real) | publicar lotes de control |
| CR-8 | E0-5 (volumen) | DDL contra volumen local |
| MA-1, MA-2 | Compose del docente (E0-5) | validar con un Compose mínimo propio |
| MA-3, MA-4 | E0-3, datos en el warehouse | tabla Parquet de prueba con el esquema E0-3 |
| MA-5 | MA-3, MA-2 | gráficos sobre la tabla de prueba |
| MA-6 | E0-4 (CLI), MA-1 | tareas apuntando al CLI, primero en local |
| MA-7 | MA-2, MA-5 | RLS sobre la tabla de prueba |

Cadena larga (nadie más puede acortarla): `EL-1 → EL-3 → CR-5 → CR-7 → MA-4 →
MA-5`.

## 6. Documentación por parte

| Archivo | Dueño | Secciones obligatorias | Reqs |
|---|---|---|---|
| `docs/etapa2/contratos.md` | los tres | E0-1…E0-6 con un ejemplo real de lote y de manifiesto | E2-1, E2-7 |
| `docs/etapa2/pipeline/extraccion.md` | Elías | esquema, corte y desempates, manifiesto, punto de control, recuperación, permisos del rol, concurrencia | E2-1…E2-3 |
| `docs/etapa2/pipeline/warehouse.md` | Cristian | grano, claves, dimensiones, particiones y su justificación, publicación y recuperación, límites | E2-4, E2-5, E2-7, E2-8 |
| `docs/etapa2/pipeline/scd2.md` | Cristian | instante de negocio, vigencias, idempotencia, límite de correcciones | SCD2 |
| `docs/etapa2/rendimiento/informe.md` | Elías | hipótesis, plan, condiciones, ≥3 corridas, resultados, dispersión, límites | E2-12 |
| `docs/etapa2/pipeline/airflow.md` | Matías | tareas y dependencias, parámetros, reintentos, reproceso, logs, concurrencia | E2-6 |
| `docs/etapa2/superset/superset.md` | Matías | datasets, 4 indicadores, filtros, última carga, caché | E2-9 |
| `docs/etapa2/superset/seguridad.md` | Matías | roles, RLS, aislamiento probado, datos sintéticos, cuentas de servicio | E2-10 |
| `docs/etapa2/matriz-requisito-prueba.md` | Matías | E2/CA ↔ prueba ↔ evidencia | todas |
| `docs/etapa2/guia.md` | Matías | comandos reproducibles y limpieza | E2-11 |

Regla: **una unidad cerrada actualiza su doc en el mismo commit**. Si la doc no
se puede escribir sin adivinar, la unidad no está terminada.

## 7. Trazabilidad y verificación

| Req | Unidades | Prueba |
|---|---|---|
| E2-1 | EL-1, EL-2, E0-1 | `TestE2_1_*` + `test_extraccion.py` |
| E2-2 | EL-3, EL-4 | `TestE2_2_*`, `test_E2_2_reintento_*` |
| E2-3 | EL-3, EL-4 | `test_E2_3_*` |
| E2-4 | CR-6 | `test_E2_4_*` |
| E2-5 | CR-1, CR-2 | `test_E2_5_*` |
| E2-6 | MA-6 | DAG + falla/reintento documentados |
| E2-7 | CR-3, CR-4, CR-8 | `test_E2_7_*` |
| E2-8 | CR-5, CR-7 | `test_E2_8_*` |
| E2-9 | MA-3, MA-4, MA-5 | `test_indicadores.py` + inspección del dashboard |
| E2-10 | EL-2, MA-7 | `test_E2_10_*`, `test_aislamiento.py` |
| E2-11 | MA-1, MA-2 | `etapa2-up.sh` desde clon limpio |
| E2-12 | EL-7 | `etapa2-bench.sh` + informe |
| SCD2 | CR-4 | `test_SCD2_*` |
| CA1–CA8 | tabla de §7.1 | `scripts/etapa2-ca*.sh` |

### 7.1 Criterios de aceptación

| CA | Quién lo demuestra | Cómo |
|---|---|---|
| CA1 instalación limpia | Matías (MA-1) | `down -v`, `up`, carga, DAG, consulta; reinicio de Spark y Metastore |
| CA2 recorrido real | Elías (EL-3) | alta y cancelación por la API → lote → hecho; reprogramación aparte |
| CA3 repetición | Cristian (CR-2) | mismo lote dos veces; hechos e indicadores iguales |
| CA4 recuperación | Elías (extracción) + Cristian (publicación) + Matías (tarea) | cortes en los tres puntos |
| CA5 calidad y orden | Cristian (CR-1, CR-2) | cuarentena con motivo; versión atrasada no revierte |
| CA6 conciliación | Matías (MA-4, MA-5) | 4 indicadores contra `esperado.json`, periodos vacíos |
| CA7 aislamiento | Matías (MA-7) | cuenta de clínica contra otra, parámetros y caché |
| CA8 regresión | Elías (EL-6) + EL-7 | `gate.sh`, smoke y experimento reproducible |

### 7.2 Comandos

```bash
docker compose up --build -d
python -m unittest discover -s etapa2/tests -v
cd api && go test ./... && go test -tags=integration ./...
./scripts/gate.sh
./scripts/etapa2-up.sh        # arranque + bootstrap + datos
./scripts/etapa2-ca.sh 3      # un CA concreto
./scripts/etapa2-bench.sh     # E2-12
```

## 8. Invariantes que ninguna unidad puede romper

1. Un hecho por `(clinica_id, cita_id)`; nunca dos por recibir dos versiones.
2. `version_aplicada` no retrocede nunca.
3. Ninguna consulta analítica se sirve con publicaciones pendientes.
4. Un lote sin manifiesto `completo` y verificado no se lee.
5. `raw/`, `warehouse/` y logs sin paciente, notas, contactos ni identificaciones.
6. El tenant nunca sale de la petición: en Superset la autorización es la RLS.
7. El oráculo y el control no se modifican para que una prueba pase.
8. Sin `UPDATE` ni `MERGE` sobre Parquet: partición completa reescrita en staging.
9. Un fallo deja estado consistente y un código de salida distinto de `0`.
10. Cada unidad deja prueba con nombre de requisito y doc actualizada.

## 9. Riesgos técnicos

| Riesgo | Mitigación |
|---|---|
| Compose del docente no llega | Compose mínimo propio con versiones fijas; MA-1 lo reemplaza al recibirlo |
| Rutas distintas por contenedor | volumen nombrado único y CA1 antes de construir encima |
| Metadatos de Hive perdidos al reiniciar | Postgres de metadatos en volumen propio; prueba de sesión nueva |
| Superset sirviendo caché vieja | invalidación documentada y probada en CA6 |
| Airflow y Spark sin RAM | una ejecución activa, recursos medidos y declarados |
| Dos personas en el mismo archivo | §3 asigna un solo dueño por carpeta |

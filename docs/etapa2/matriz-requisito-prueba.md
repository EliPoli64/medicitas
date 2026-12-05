# Matriz requisito ↔ prueba ↔ evidencia (Etapa 2 completa)

Una fila por requisito E2/SCD2/CA, con la prueba que lo ejercita y dónde vive la
evidencia. Los documentos de avance son hipótesis: manda esta tabla y el
resultado de `./scripts/gate.sh` / `./scripts/etapa2-test.sh`.

| ID | Requisito / unidad | Prueba | Evidencia | Estado |
|----|-------------------|--------|-----------|--------|
| E2-1 | Versión por cita y esquema sin PII | `TestE2_1_*`, `test_E0_1_*`, `test_E2_10_*` (extracción) | `db/migrations/08_version_cita.sql`, `etapa2/jobs/comun/esquema.py`, `origen_etl_integration_test.go` | Hecho |
| E2-2 | Incremental con candado y punto de control | `TestE2_2_*`, `test_E2_2_*` | `etapa2/jobs/extraccion/{candado,corte,punto}.py` | Hecho |
| E2-3 | Lotes con manifiesto atómico y reintento | `test_E2_3_*` | `manifiesto.py`, `lote.py`; lote completo no se pisa sin `--rehacer` | Hecho |
| E2-4 | Histórica + incremental sin huecos | `test_E2_4_historica_mas_incremental_sin_huecos_ni_duplicados` | `procesar.py`; corrida DAG con `desde=2020-01-01` | Hecho |
| E2-5 | PySpark, validación, dedup y cuarentena | `test_E2_5_*`, `test_E2_3_lote_repetido_no_duplica` | `validacion.py`, `dedup.py` | Hecho |
| E2-6 | DAG de Airflow y reproceso | `test_dag.py`, `test_E2_6_corrida_*`, `test_E2_6_corrida_programada_reintenta_tras_falla`, `test_CA2_*` | `etl_medicitas.py`; manual + scheduler crea `scheduled__*` (`next_dagrun` vencido) + `try_number>=2` (`E2_AIRFLOW_R3=1`) | Hecho (MA-D20) |
| E2-7 | Estrella Parquet y catálogo Hive | `test_E2_7_*`, `test_SCD2_*` | `ddl/01_metastore.sql`, `jobs/catalogo/registrar.py` | Hecho (catálogo compartido tras reinicio) |
| E2-8 | Actualizaciones idempotentes y sin parciales | `test_E2_8_*`, `test_lectura_externa.py` | `publicar.py`, `staging.py`, `lectura_externa.py`; `estado_publicacion` + pausa Thrift (B-02) | Hecho |
| E2-9 | Cuatro indicadores y dashboard | `test_indicadores.py`, `test_E2_9_dashboard_*`, `test_E2_6_corrida_completa_*` | `jobs/indicadores/consultas/*.sql`, `verificar.py`, `crear_dashboard.py` | Hecho; inspección visual **no verificada** |
| E2-10 | Aislamiento y privacidad | `TestE2_10_RolEtlLeeSoloLoAnalitico`, `test_E2_10_*` | RLS Superset, privilegios por columna (migración 11), caché apagada | Hecho; probado sobre control y sobre el pipeline |
| E2-11 | `docker compose up --build -d` único | `test_E2_11_*`, checklist CA1 | `docker-compose.yml`, `scripts/etapa2-up.sh` | Hecho; CA1 repetido 2026-12-04 con volúmenes `mc_ca1_*` vacíos |
| E2-12 | Optimización medida | `scripts/etapa2-bench.sh`, `benchmark.py` | `docs/etapa2/rendimiento/informe.md` (5 000 000 hechos, 5 corridas) | Hecho; medición sobre vistas Parquet equivalentes, no sobre el catálogo |
| SCD2 | Historia de profesional | `test_SCD2_*`, `test_E2_7_*`, `test_E2_5_scd2_desde_el_oltp` | `scd2.py`; `PATCH /profesionales/:id` con `especialidadId` (`catalog_integration_test.go`) y cambio real en OLTP + dos corridas del DAG | Hecho (endpoint + mutación directa en la prueba del pipeline) |
| CA1 | Instalación limpia y persistencia | Checklist `docs/etapa2/guia.md` § CA1, `test_E2_11_*` | Proyecto `mc_ca1` 2026-12-04: up limpio, carga, DAG, reinicio, `analitica` + dashboard 200 | Hecho |
| CA2 | API → DAG → warehouse | `test_CA2_recorrido_api_a_warehouse` | `etapa2-test` (`E2_CA2=1`) | Hecho |
| CA3 | Lote repetido no duplica | `test_E2_3_lote_repetido_no_duplica`, `test_E2_8_publicacion_completa_repetible_y_conciliada` | `dedup.py`, `publicar.py` | Hecho |
| CA4 | Recuperación en extracción, tarea y publicación | `test_E2_8_publicacion_interrumpida_*`, `test_E2_8_kill9_real_*`, `test_E2_2_*` | marcador pendiente, `estado_publicacion`, SIGKILL al publicador + reintento que concilia 13 | Hecho (kill -9 del proceso publicador; no de una task Airflow) |
| CA5 | Cuarentena y versión atrasada | `test_E2_5_*`, `test_E2_5_version_atrasada_no_revierte_el_estado` | `validacion.py`, `dedup.py` | Hecho |
| CA6 | Conciliación de 4 indicadores | `test_E2_9_*`, `test_E2_6_corrida_completa_concilia_y_publica`, `test_E2_9_verificar_lee_el_warehouse_y_no_el_oraculo`, `verificar --warehouse` | `esperado.json`; el CLI falla si `analitica.hecho_cita` no existe (B-01) | Hecho sobre el warehouse; vista visual no verificada |
| CA7 | Aislamiento entre clínicas | 6 casos de `test_aislamiento.py` | Roles/RLS, caché fría, parámetros, chart/dashboard sin escritura | Hecho sobre el control |
| CA8 | Regresión de Etapa 1 y medición | `scripts/gate.sh`, `e2e-smoke.sh` (125/125), `etapa2-bench.sh` | `docs/harness/TESTING.md`, `informe.md` | Hecho |

## Evidencia faltante (no maquillada)

- Inspección visual del dashboard y refresco con el tablero abierto (CA6).
- Video de defensa (MA-8) y exportación `.zip` de Superset (MA-D12 mantiene
  el script; el zip es opcional y el bootstrap importa `assets/*.zip`).
- Tags: `etapa1-v1.0` / `etapa2-v1.0` (versionado; no son prueba automática).
- Reloj de pared 24 h: no se espera; R3 vence `next_dagrun` y el scheduler
  crea `scheduled__*` + reintento real (MA-D20).

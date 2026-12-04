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
| E2-6 | DAG de Airflow y reproceso | `test_dag.py`, `test_E2_6_corrida_*`, `test_CA2_*` | `etapa2/airflow/dags/etl_medicitas.py`; DAG real en `etapa2-test` | Hecho; fallo/reintento probado de forma estructural, no con reloj |
| E2-7 | Estrella Parquet y catálogo Hive | `test_E2_7_*`, `test_SCD2_*` | `ddl/01_metastore.sql`, `jobs/catalogo/registrar.py` | Hecho (catálogo compartido tras reinicio) |
| E2-8 | Actualizaciones idempotentes y sin parciales | `test_E2_8_*` | `publicar.py`, `staging.py`; barrera `estado_publicacion` + staging por partición | Hecho; la barrera cubre datasets de Superset, no lecturas físicas de admin |
| E2-9 | Cuatro indicadores y dashboard | `test_indicadores.py`, `test_E2_9_dashboard_*`, `test_E2_6_corrida_completa_*` | `jobs/indicadores/consultas/*.sql`, `verificar.py`, `crear_dashboard.py` | Hecho; inspección visual **no verificada** |
| E2-10 | Aislamiento y privacidad | `TestE2_10_RolEtlLeeSoloLoAnalitico`, `test_E2_10_*` | RLS Superset, privilegios por columna (migración 11), caché apagada | Hecho; probado sobre control y sobre el pipeline |
| E2-11 | `docker compose up --build -d` único | `test_E2_11_*`, checklist CA1 | `docker-compose.yml`, `scripts/etapa2-up.sh` | Parcial: falta repetir con volúmenes vacíos |
| E2-12 | Optimización medida | `scripts/etapa2-bench.sh`, `benchmark.py` | `docs/etapa2/rendimiento/informe.md` (5 000 000 hechos, 5 corridas) | Hecho; medición sobre vistas Parquet equivalentes, no sobre el catálogo |
| SCD2 | Historia de profesional | `test_SCD2_*`, `test_E2_7_*` | `jobs/transformacion/scd2.py`, `docs/etapa2/pipeline/scd2.md` | Hecho; el cambio de especialidad no tiene endpoint de API |
| CA1 | Instalación limpia y persistencia | Checklist `docs/etapa2/guia.md` § CA1, `test_E2_11_*` | Reinicios de Metastore/Thrift/Superset en `test_infraestructura.py` | Parcial: no repetido con volúmenes vacíos |
| CA2 | API → DAG → warehouse | `test_CA2_recorrido_api_a_warehouse` | `etapa2-test` (`E2_CA2=1`) | Hecho |
| CA3 | Lote repetido no duplica | `test_E2_3_lote_repetido_no_duplica`, `test_E2_8_publicacion_completa_repetible_y_conciliada` | `dedup.py`, `publicar.py` | Hecho |
| CA4 | Recuperación en extracción, tarea y publicación | `test_E2_8_publicacion_interrumpida_bloquea_y_reintenta`, `test_E2_2_*` | `publicacion.pendiente.json`, `estado_publicacion`, respaldos de partición | Parcial: el corte es inyectado, no `kill -9` de una tarea real |
| CA5 | Cuarentena y versión atrasada | `test_E2_5_*`, `test_E2_5_version_atrasada_no_revierte_el_estado` | `validacion.py`, `dedup.py` | Hecho |
| CA6 | Conciliación de 4 indicadores | `test_E2_9_*`, `test_E2_6_corrida_completa_concilia_y_publica`, `test_E2_9_verificar_lee_el_warehouse_y_no_el_oraculo`, `verificar --warehouse` | `esperado.json`; el CLI falla si `analitica.hecho_cita` no existe (B-01) | Hecho sobre el warehouse; vista visual no verificada |
| CA7 | Aislamiento entre clínicas | 6 casos de `test_aislamiento.py` | Roles/RLS, caché fría, parámetros, chart/dashboard sin escritura | Hecho sobre el control |
| CA8 | Regresión de Etapa 1 y medición | `scripts/gate.sh`, `e2e-smoke.sh` (125/125), `etapa2-bench.sh` | `docs/harness/TESTING.md`, `informe.md` | Hecho |

## Evidencia faltante (no maquillada)

- Instalación limpia con volúmenes nuevos (CA1) y disparo programado real de
  Airflow: no repetidos en la revisión externa del 2026-12-03.
- Inspección visual del dashboard y refresco con el tablero abierto (CA6).
- Interrupción con `kill -9` de una tarea de Airflow (CA4): la prueba actual
  inyecta el fallo en la publicación.
- Cambio de especialidad originado por la API y recorrido hasta SCD2 (R7).
- Video de defensa, tags de entrega y exportación de Superset: entregables
  externos/versionado, no cubiertos por esta matriz.

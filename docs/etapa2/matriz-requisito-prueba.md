# Matriz requisito ↔ prueba ↔ evidencia (frente MA)

Tras la integración I-1…I-4, los hechos ya no vienen de la fixture: los
publica el pipeline de CR y los registra el Metastore compartido. La fixture
(`publicar_fixture`, lote `fixture-control`) queda solo como ayuda de pruebas.

| ID | Requisito / unidad | Prueba | Evidencia | Notas |
|----|-------------------|--------|-----------|-------|
| E2-6 | DAG completo, modo conciliación | `test_E2_6_corrida_completa_concilia_y_publica` | `etapa2/tests/test_infraestructura.py` | Lotes del control por `procesar/publicar/registrar`; `verificar --warehouse` |
| E2-6 | DAG completo, lote real OLTP | `test_E2_6_corrida_dag_real_lote_oltp` | etapa final `E2_DAG_REAL=1` de `etapa2-test` | Desde warehouse vacío; `ultima_carga` con lote real |
| E2-7 | Metastore + consulta Thrift por nombre | `test_E2_7_thrift_consulta_por_nombre_en_sesion_nueva` | `etapa2/tests/test_infraestructura.py` | Sonda `probe_e2_7` |
| E2-7 | Catálogo CR en Metastore compartido | `test_E2_7_catalogo_compartido_tras_reiniciar` | `etapa2/tests/test_infraestructura.py` | Ubicación `/data/warehouse/<tabla>`, no la de la fixture |
| E2-7 | Fixture en Metastore (ayuda de control) | `test_E2_7_fixture_en_metastore_en_sesion_nueva` | `etapa2/tests/test_indicadores.py` | Requiere `E2_INFRA=1`; ya no alimenta Superset |
| E2-9 | Dashboard sin OLTP; datasets Hive | `test_E2_9_dashboard_sin_oltp_y_con_datasets_analitica` | `etapa2/tests/test_superset_dashboard.py` | Host (sin Docker) |
| E2-9 | Valores vs `control/esperado.json` | `test_E2_9_dashboard_datos_concuerdan_con_esperado` | `etapa2/tests/test_superset_dashboard.py` | Sobre hechos del pipeline (`ultima_carga=lote incremental`) |
| E2-10 | Aislamiento por clínica en Superset | `test_E2_10_*` (6 casos) | `etapa2/tests/test_aislamiento.py` | Caché apagada (MA-7) |
| E2-11 | Metastore persiste tras reinicio | `test_E2_11_metastore_responde_y_persiste_tras_reinicio` | `etapa2/tests/test_infraestructura.py` | Reinicio vía Docker socket |
| E2-11 | Superset 4.1.4 bootstrap + Thrift | `test_E2_11_superset_bootstrap_idempotente_y_conectado` | `etapa2/tests/test_infraestructura.py` | Sin PostgreSQL OLTP |
| CA1 | Instalación única + persistencia tras reinicio | Checklist manual | [`docs/etapa2/guia.md`](guia.md) § CA1 | Proyecto Compose `mc_ca1` |
| CA2 | Recorrido API → DAG → hecho | `test_CA2_recorrido_api_a_warehouse` | etapa final `E2_CA2=1` de `etapa2-test` | Cancelar/reprogramar por API; `version_aplicada` y `cita_origen_id` por Thrift |
| CA6 | Indicadores contra control | `test_E2_6_corrida_completa_concilia_y_publica` + `test_E2_9_verificar_lee_el_warehouse_y_no_el_oraculo` + `test_E2_9_dashboard_datos_*` | Hechos del pipeline | `verificar --warehouse` concilia `analitica.*` (B-01); periodos vacíos vía `test_control.py` |
| CA7 | Aislamiento entre clínicas | `test_E2_10_*` | `etapa2/tests/test_aislamiento.py` | Sobre hechos del pipeline |

**No verificado:** inspección visual del tablero Superset; hardware/recursos (E2-12, de Elías).

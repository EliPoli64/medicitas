# Matriz requisito ↔ prueba ↔ evidencia (frente MA)

Bloque Matías sobre el **fixture provisional** (`jobs/indicadores/publicar_fixture`, lote
`fixture-control`). Los hechos de producción dependen de CR (E0-3, transformar/publicar).

| ID | Requisito / unidad | Prueba | Evidencia | Notas |
|----|-------------------|--------|-----------|-------|
| E2-7 | Metastore + consulta Thrift por nombre | `test_E2_7_thrift_consulta_por_nombre_en_sesion_nueva` | `etapa2/tests/test_infraestructura.py` | Sonda `probe_e2_7` |
| E2-7 | Catálogo `analitica.*` desde fixture | `test_E2_7_fixture_en_metastore_en_sesion_nueva` | `etapa2/tests/test_indicadores.py` | Requiere `E2_INFRA=1` |
| E2-9 | Dashboard sin OLTP; datasets Hive | `test_E2_9_dashboard_sin_oltp_y_con_datasets_analitica` | `etapa2/tests/test_superset_dashboard.py` | Host (sin Docker) |
| E2-9 | Valores vs `control/esperado.json` | `test_E2_9_dashboard_datos_concuerdan_con_esperado` | `etapa2/tests/test_superset_dashboard.py` | Fixture provisional |
| E2-10 | Aislamiento por clínica en Superset | `test_E2_10_*` (6 casos) | `etapa2/tests/test_aislamiento.py` | Caché apagada (MA-7) |
| E2-11 | Metastore persiste tras reinicio | `test_E2_11_metastore_responde_y_persiste_tras_reinicio` | `etapa2/tests/test_infraestructura.py` | Reinicio vía Docker socket |
| E2-11 | Superset 4.1.4 bootstrap + Thrift | `test_E2_11_superset_bootstrap_idempotente_y_conectado` | `etapa2/tests/test_infraestructura.py` | Sin PostgreSQL OLTP |
| CA1 | Instalación única + persistencia tras reinicio | Checklist manual | [`etapa2/README.md`](../../etapa2/README.md) § CA1 | Proyecto Compose `mc_ca1` |
| CA6 | Indicadores contra control | `test_E2_9_dashboard_datos_*` + oráculo `test_control.py` | Fixture provisional | Hechos reales: bloqueo CR |
| CA7 | Aislamiento entre clínicas | `test_E2_10_*` | `etapa2/tests/test_aislamiento.py` | — |

**Bloqueos CR:** E0-3 (estrella y particiones), E0-4 (CLI transformar/publicar). Hasta
cerrarlos, el DAG no puede demostrar CA2–CA5 con hechos de lote real.

**No verificado:** inspección visual del tablero Superset; hardware/recursos (E2-12).
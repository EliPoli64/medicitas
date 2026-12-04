# Seguridad analítica (E2-10, CA7)

Superset no usa Keycloak. Las cuentas de clínica son usuarios locales del
metadato de Superset y **no** tienen credencial del OLTP ni de Thrift: la única
vía es la API de Superset, con la conexión `analitica` que ya corre como `hive`.

## Roles y cuentas

| Rol | Clínica en la cláusula | Variables (defecto local) |
|-----|------------------------|---------------------------|
| `clinica_norte` | `clinica-norte` | `SUPERSET_CLINICA_NORTE_USERNAME` / `PASSWORD` (`clinica_norte`) |
| `clinica_sur` | `clinica-sur` | `SUPERSET_CLINICA_SUR_USERNAME` / `PASSWORD` (`clinica_sur`) |
| `clinica_centro` | `clinica-centro` | `SUPERSET_CLINICA_CENTRO_USERNAME` / `PASSWORD` (`clinica_centro`) |
| `clinica_este` | `clinica-este` | `SUPERSET_CLINICA_ESTE_USERNAME` / `PASSWORD` (`clinica_este`) |

`clinica_centro` cubre el seed real (`seed/catalog.py` crea norte/centro/sur);
`clinica_este` se conserva para el universo del control, que sí tiene esa
clínica. Una cuenta sin clínica correspondiente en el warehouse ve vacío, no
datos ajenos.

Cada rol parte de **Gamma** y se queda sin:

- SQL Lab (`SQLLab`, editor, consultas guardadas),
- edición de datasets, conexiones, reglas RLS, **charts y dashboards**,
- `all_datasource_access` / `all_database_access`.

El acceso a datos es solo `datasource_access` de los datasets que usa el
dashboard `indicadores`. `bootstrap.sh` llama
[`aplicar_rls.py`](../../../etapa2/superset/aplicar_rls.py) después de crear el
dashboard. Las definiciones están en [`etapa2/superset/rls/*.json`](../../../etapa2/superset/rls).
Repetir el bootstrap actualiza cláusulas, permisos y contraseñas; no duplica
reglas ni usuarios.

El admin (`SUPERSET_ADMIN_*`) no lleva estos roles: no le aplica la RLS Regular
y ve las tres clínicas. Esa cuenta queda para el evaluador. Airflow, Superset y
Keycloak se publican en `127.0.0.1`; las claves de ejemplo (`admin`) solo valen
en local y `etapa2-up.sh` avisa si siguen puestas.

## Reglas

Un dataset entra en el JSON solo si tiene columna `clinica_id`. La cláusula es
siempre `clinica_id='<id>'` (filtro Regular, una regla por dataset y por rol).

| Dataset | `clinica_id` | ¿Lo usa un gráfico? | Rol de clínica |
|---------|--------------|---------------------|----------------|
| `ind_conteo`, `ind_ausentismo`, `ind_cancelacion`, `ind_anticipacion`, `ind_ultima_carga` | sí | sí | acceso + RLS |
| `hecho_cita`, `dim_clinica`, `dim_servicio`, `dim_profesional` | sí | no | RLS, sin acceso directo |
| `dim_fecha`, `ultima_carga` (física) | no | no | sin acceso y sin regla |

`dim_fecha` es el calendario compartido. `ultima_carga` física es una fila global
del lote. La tarjeta del dashboard lee el virtual `ind_ultima_carga`
(`ultima_carga` × `dim_clinica`), que sí tiene `clinica_id` y sí lleva RLS.
El SQL del virtual lo ejecuta la conexión `hive`; el rol no necesita abrir
`dim_fecha` ni la tabla física.

Si más adelante un gráfico apunta a un dataset sin `clinica_id`,
`aplicar_rls.py` aborta: no hay cláusula que aísle esa consulta.

## Caché

Superset no parte la caché de datos según la regla RLS del usuario. Por eso los
gráficos y datasets expuestos siguen con `cache_timeout = -1` y
`DATA_CACHE_CONFIG` en `NullCache` (ver [`superset.md`](superset.md)). Cada
consulta va a Hive. La prueba exige `is_cached` falso y `cache_timeout` `-1`.

## Matriz probada

`etapa2/tests/test_aislamiento.py`, cuenta `clinica_norte`, contra Superset
vivo (`scripts/etapa2-test`). En el host se omiten por `E2_INFRA`.

| Prueba | Qué demuestra |
|--------|----------------|
| `test_E2_10_grafico_solo_filas_de_la_clinica` | El gráfico de conteo solo devuelve `clinica-norte`. |
| `test_E2_10_consulta_dataset_solo_clinica` | La consulta del dataset `ind_conteo` es solo norte. `dim_fecha` y `ultima_carga` responden 403. |
| `test_E2_10_parametro_manipulado_no_trae_otra_clinica` | Filtro y `url_params` con `clinica-sur` no devuelven filas del sur (la RLS se combina con AND). |
| `test_E2_10_cache_no_entrega_datos_de_otra_clinica` | Se calienta la consulta como norte y como admin; sur y norte no reciben filas ajenas. La respuesta no viene de caché. |
| `test_E2_10_editar_dataset_conexion_o_sql_lab_prohibido` | `PUT` de dataset, `PUT` de la conexión y `POST` de SQL Lab responden 403. |
| `test_E2_10_admin_ve_las_tres_clinicas` | Control positivo: el admin ve norte, sur y este. |

## Límite

Un rol de clínica puede seguir guardando un gráfico (Gamma trae `can_write` sobre
Chart). No puede apuntar esa consulta a `dim_fecha` ni a `ultima_carga`: no tiene
`datasource_access` sobre ellas. Las tablas base con `clinica_id` tienen regla
pero tampoco están en el rol; consultarlas da 403.

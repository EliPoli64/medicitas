# Assets de Superset

El dashboard E2-9 **no va en un zip**. Lo crea
[`../crear_dashboard.py`](../crear_dashboard.py), idempotente, y
[`../bootstrap.sh`](../bootstrap.sh) lo ejecuta en cada arranque (sin clics).

Superset 4.1.4 aún no sirve HTTP cuando corre el bootstrap (gunicorn arranca
después), así que el script usa el ORM (`create_app`), no la API REST. Un zip
opaco no hace falta: el Python es el artefacto versionado.

Si más adelante se exporta un `.zip`, el bootstrap también lo importa con
`superset import-dashboards`. Esta carpeta puede quedarse vacía.

No commitear secretos ni credenciales. La conexión es la Hive `analitica` que
ya registró `crear_conexion.py`; aquí no hay DSN del OLTP.

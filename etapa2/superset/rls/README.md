# RLS por clínica (E2-10)

Tres roles: `clinica_norte`, `clinica_sur`, `clinica_este`. Cada `*.json` trae
una regla por dataset con `clinica_id` (`clinica_id='<id>'`).

`acceso: true` solo en los datasets del dashboard. `dim_fecha` y la
`ultima_carga` física no están: no tienen `clinica_id` y el rol no las abre.

Los aplica `../aplicar_rls.py` (idempotente, desde `bootstrap.sh`).
Detalle y matriz de pruebas: `docs/etapa2/superset/seguridad.md`.

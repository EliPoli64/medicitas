# RLS y roles por clínica (MA-7)

Aquí irán los artefactos de **aislamiento en Superset** (requisito E2-10, CA7):

- Definiciones de **roles por clínica** (p. ej. `clinica_norte`, `clinica_sur`).
- **Reglas RLS** sobre todos los datasets expuestos (`*.json` u otro formato
  acordado en MA-7).
- Restricciones documentadas: sin SQL Lab, sin edición de datasets/RLS/conexiones,
  sin acceso al volumen ni al Metastore.

**Depende de MA-5** (datasets/dashboard versionados en `../assets/`) y de **MA-7**
(pruebas en `etapa2/tests/test_aislamiento.py`).

**Hoy vacío:** el bootstrap MA-2 solo prepara el esqueleto; roles y RLS se
añaden cuando existan el servicio Superset y los datasets publicados.
# Contratos del pipeline (etapa E0)

Interfaces congeladas entre frentes de la Etapa 2. **Cambiar un contrato exige
acuerdo de los tres** y un commit que actualice este archivo y el código en el
mismo movimiento. Plan y dueños: [`plan-trabajo.md`](plan-trabajo.md).

| ID | Contrato | Dueño | Estado |
|----|----------|-------|--------|
| E0-1 | Esquema de extracción | Elías | **cerrado** |
| E0-2 | Lote crudo y manifiesto | Elías | **cerrado** |
| E0-3 | Estrella, catálogo y particiones | Cristian | propuesto (borrador en `plan-trabajo.md` §2.3) |
| E0-4 | CLI y línea de contadores | Cristian | **cerrado para extracción** (transformación/publicación pendientes) |
| E0-5 | Servicios, volúmenes y variables `ETL_*` | Matías | pendiente de su Compose |
| E0-6 | Rol SQL `medicitas_etl` | Elías | **cerrado** |

## E0-1 · Esquema de extracción

Fuente única: `etapa2/jobs/comun/esquema.py`. El `SELECT` se genera desde esa
lista; nunca `SELECT *`. Lo que no está en la lista no sale del OLTP.

| Lote | Columnas (destino) | Origen |
|------|--------------------|--------|
| `citas` (incremental) | `cita_id`, `clinica_id`, `profesional_id`, `servicio_id`, `creado_en`, `inicio`, `fin`, `estado`, `cita_origen_id`, `version`, `actualizado_en` | `"Cita"` |
| `profesionales` (snapshot) | `profesional_id`, `clinica_id`, `especialidad`, `activo`, `actualizado_en` | `"Profesional"` ⋈ `"Especialidad"` |
| `clinicas` (snapshot) | `clinica_id`, `identificador`, `nombre`, `zona_horaria` | `"Clinica"` |
| `servicios` (snapshot) | `servicio_id`, `clinica_id`, `nombre`, `duracion_minutos`, `especialidad` | `"Servicio"` ⋈ `"Especialidad"` |

Reglas:
- Tipos admitidos: `string`, `timestamp` (UTC), `bigint`, `boolean`.
- Prohibidas (E2-10): paciente, contacto, nota clínica, usuario, identificación,
  motivo de cancelación y quién canceló. `esquema.validar_todas()` falla si
  alguna se cuela.
- `version` la mantiene el motor (migración 08) y es la base del dedup de B.
- Los nombres son los de `etapa2/control/*.csv`: el lote real y el de control
  son intercambiables.

## E0-2 · Lote crudo y manifiesto

```
$ETL_RAW_DIR/lotes/<loteId>/            # loteId = 20261130T100003123456Z (corte UTC)
├── citas/part-00000-….parquet
├── profesionales/part-00000-….parquet
├── clinicas/part-00000-….parquet
├── servicios/part-00000-….parquet
└── _MANIFEST.json                      # último, escrito con rename atómico
```

```json
{
  "loteId": "20261130T100003123456Z",
  "esquema": 1,
  "corteDesde": {"actualizadoEn": "2026-11-29T23:00:00+00:00", "citaId": "c05…"},
  "corteHasta": {"actualizadoEn": "2026-11-30T10:00:03.123456+00:00", "citaId": "ffffffff-…"},
  "filas": {"citas": 27, "profesionales": 4, "clinicas": 3, "servicios": 6},
  "sha256": {"citas/part-00000-….parquet": "…"},
  "estado": "completo",
  "creadoEn": "2026-11-30T10:00:04+00:00"
}
```

**Lote listo** (lo que exige `manifiesto.verificar`): manifiesto presente y con
todos los campos, `estado == "completo"`, cada archivo del `sha256` existe y su
hash coincide. Cualquier otra cosa no existe para el pipeline y se conserva para
auditoría. `corteDesde` es `null` en la carga histórica.

## E0-4 · CLI y línea de resultado

```bash
python -m jobs.extraccion.extraer    --lote <id|auto> --desde <iso>
python -m jobs.transformacion.procesar --lote <id>          # pendiente (B)
python -m jobs.publicacion.publicar    --lote <id> [--dry-run]  # pendiente (B)
python -m jobs.indicadores.verificar   --esperado etapa2/control/esperado.json  # pendiente (C)
```

Una sola línea JSON en stdout; el diagnóstico va a stderr:

```json
{"unidad": "extraccion", "lote": "…", "leidas": 27, "validas": 27,
 "rechazadas": 0, "aplicadas": 0, "particiones": 0, "estado": "ok", "detalle": ""}
```

Códigos: `0` ok · `2` rechazo de validación (nada aplicado) · `3` infraestructura.
Nunca `0` con el trabajo a medias. Implementación: `jobs/comun/salida.py`.

## E0-6 · Rol `medicitas_etl`

`db/migrations/09_rol_etl.sql`.

- `NOLOGIN` en la migración; la contraseña la fija el arranque desde
  `ETL_DB_PASSWORD` (nada de secretos en el repositorio).
- `SELECT` solo en `"Cita"`, `"Clinica"`, `"Profesional"`, `"Servicio"`,
  `"Especialidad"`.
- `BYPASSRLS` a propósito: el extractor ve todas las clínicas. El aislamiento
  entre clínicas se impone en la consulta analítica (E2-10), no en la extracción.
- Variable de conexión: `ETL_DB_DSN=postgres://medicitas_etl:<clave>@db:5432/medicitas`.

## Pendientes que bloquean

| Contrato | Qué falta | Dueño |
|----------|-----------|-------|
| E0-3 | Cerrar nombres, columnas y partición de la estrella | Cristian |
| E0-5 | Servicios Spark/Thrift/Superset, volúmenes `mc_raw`/`mc_warehouse` y `ETL_RAW_DIR`/`ETL_WAREHOUSE_DIR` | Matías |
| E0-4 | CLI de transformación y publicación | Cristian |

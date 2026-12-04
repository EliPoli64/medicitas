# Extracción del OLTP (E2-1, E2-2, E2-3)

Dueño: Elías. Contrato del lote: [`contratos.md`](../contratos.md) (E0-1, E0-2).
Código: `etapa2/jobs/{comun,extraccion}/`. Pruebas: `etapa2/tests/test_extraccion.py`
y `api/internal/platform/postgres/origen_etl_integration_test.go`.

## 1. Qué garantiza

| Req | Garantía | Prueba |
|-----|----------|--------|
| E2-1 | Cada cambio de negocio sube `"Cita"."version"` en la misma transacción; ninguna columna clínica sale del OLTP | `TestE2_1_VersionAvanzaConCadaCambio`, `TestE2_1_VersionNoSeInventaAlInsertar`, `test_E2_10_ninguna_columna_es_de_paciente_ni_de_nota` |
| E2-2 | La ventana se pide por `(actualizadoEn, id)` con el corte tomado bajo candado; no pierde cambios ni repite filas | `TestE2_2_ConfirmacionTardiaQuedaPorDebajoDelMaximo`, `test_E2_2_empate_de_marca_no_pierde_la_segunda_fila` |
| E2-3 | Un lote a medias no se lee; el punto de control avanza solo tras verificar el lote; la extracción real deja manifiesto completo | `test_E2_3_*` |

## 2. Por qué este corte

Avanzar al máximo `actualizadoEn` pierde datos: la marca es la del **inicio** de
la transacción, así que una transacción lenta confirma después de otra más nueva
y queda por debajo del máximo (`TestE2_2_ConfirmacionTardiaQuedaPorDebajoDelMaximo`).
La extracción pausa brevemente las escrituras y toma el corte dentro de la pausa:

```
BEGIN (autocommit=false)
LOCK TABLE "Cita" IN SHARE MODE      -- bloquea INSERT/UPDATE/DELETE; deja leer
                                     -- exige GRANT MAINTAIN (migración 10, PG 18)
SELECT clock_timestamp()             -- corte superior ya definitivo
...lecturas de Spark (otras conexiones, sin bloqueo)...
ROLLBACK                             -- suelta el candado
```

- Es una pausa corta y explícita, permitida por la spec; el OLTP sigue leyendo.
- `clock_timestamp()` (no `now()`) porque `now()` es la hora de inicio de la
  transacción, anterior a la concesión del candado.
- El extremo superior es el uuid de tope `ffffffff-…`: equivale a «todo lo que
  haya hasta esta marca» sin leer el id de la última fila.
- La ventana es `> desde AND <= hasta`, ordenada por `(actualizadoEn, id)`.
  Reprogramar deja original e hija con la misma marca; sin el desempate por id
  una de las dos se perdería.
- Si el proceso muere, la conexión muere y el candado se libera con ella.

## 3. Punto de control

`$ETL_ESTADO_DIR/punto_control.json` (por defecto `<warehouse>/_estado/`):

```json
{"cursor": {"actualizadoEn": "2026-11-30T10:00:03.123456+00:00", "citaId": "…"},
 "loteId": "20261130T100003123456Z", "actualizadoEn": "2026-11-30T10:00:04+00:00"}
```

- Avanza **solo** después de `manifiesto.verificar`, con el máximo real leído.
- Nunca retrocede (`punto.avanzar` devuelve `False` y no escribe).
- Es independiente del estado de aplicación del warehouse (lo lleva B): aquí se
  registra qué se extrajo, no qué se aplicó.

## 4. Recuperación

| Falla | Estado en disco | Siguiente ejecución |
|-------|-----------------|---------------------|
| Mientras escribe Parquet | directorio sin manifiesto (o parcial) | reescribe el lote; el incompleto queda para auditoría |
| Antes del manifiesto | archivos sin `_MANIFEST.json` | ídem; nadie leyó el lote |
| Después del manifiesto, antes del checkpoint | lote completo, checkpoint viejo | relee la misma ventana; B deduplica por versión |
| Después del checkpoint | nada pendiente | avanza con la ventana siguiente |
| Proceso muerto con el candado tomado | candado liberado por la conexión | reintento limpio |

Releer es seguro: no hay pérdida silenciosa y el duplicado lo absorbe la carga
idempotente (E2-8). Lo que nunca ocurre es avanzar el cursor sobre un lote que no
está completo en disco.

## 5. Permisos y datos

El extractor conecta como `medicitas_etl` (migraciones 09 y 10): solo `SELECT` sobre
citas y dimensiones, más `MAINTAIN` sobre `"Cita"` para el `LOCK SHARE` del corte.
En PostgreSQL 18 ese candado exige `MAINTAIN`, `UPDATE`, `DELETE` o `TRUNCATE`;
`MAINTAIN` no abre lectura ni escritura de filas y `REFERENCES` no lo habilita.
`INSERT`, `UPDATE` y `DELETE` siguen denegados. `BYPASSRLS` está justificado porque
el warehouse agrega todas las clínicas. El aislamiento por clínica se impone en
Superset (E2-10). `Paciente`, `ContactoPaciente`, `NotaClinica`, `Usuario` y
`Auditoria` no son legibles por esa cuenta (`TestE2_10_RolEtlLeeSoloLoAnalitico`).

## 6. Cómo se corre

```bash
# desde etapa2/ (o PYTHONPATH=etapa2)
ETL_DB_DSN=postgres://medicitas_etl:<clave>@localhost:5432/medicitas \
ETL_RAW_DIR=/tmp/raw ETL_WAREHOUSE_DIR=/tmp/wh \
python -m jobs.extraccion.extraer

# reprocesar una ventana concreta (extremos ISO 8601 con zona)
python -m jobs.extraccion.extraer --desde 2026-11-01T00:00:00Z
python -m jobs.extraccion.extraer \
  --desde 2026-11-01T00:00:00Z --hasta 2026-12-01T00:00:00Z

# el lote se nombra solo con el corte; "auto" equivale a omitir --lote
python -m jobs.extraccion.extraer --lote auto
```

- `--hasta` se acota al reloj que devuelve la base con el candado tomado: si se
  pide una fecha futura, el lote llega hasta el corte real y la línea JSON lo
  indica en `detalle`. Un `--desde`/`--hasta` invertido o sin zona sale con
  código `2` (validación), no con `3`.
- `--lote` admite letras, números, `.`, `_` y `-`; no puede contener `/` ni
  `..` (evita escribir fuera de `lotes/`). `auto` o vacío usan el identificador
  determinista del corte.
- El punto de control avanza al máximo real leído, no al `--hasta` pedido.
- `--lote X` sobre un lote ya completo no vuelve a extraer ni lo borra: el DAG
  lo reutiliza para reprocesar. `--rehacer` fuerza la relectura.
- Una corrida programada (sin `--desde`/`--hasta`) primero aplica cualquier lote
  completo no publicado cuyo corte no esté detrás del punto de control; así un
  fallo entre extraer y publicar no deja el lote huérfano.
- Para una prueba aislada, fija **las tres** rutas: `ETL_RAW_DIR`,
  `ETL_WAREHOUSE_DIR` y `ETL_ESTADO_DIR`. El Compose fija la última en
  `/data/warehouse/_estado`; si solo cambias el warehouse, el checkpoint se
  escribe en el volumen compartido.

## 7. Límites y lo no verificado

- **Verificado con la pila (2026-12-03):** escritura de Parquet con Spark, candado
  JDBC real, lectura con el driver y manifiesto completo; la extracción real leyó
  269 citas y quedó como `test_E2_3_extraccion_real_*` (con `E2_INFRA=1`). La
  lógica sin Spark está probada en `test_extraccion.py`.
- Lo que sigue sin verificar es la corrida completa del DAG con transformación y
  publicación (CR-6/CR-7 + MA-6), fuera del tramo de Elías.
- La pausa de escritura dura lo que tarde la lectura de las cuatro fuentes; con
  volúmenes grandes conviene acotar la ventana (`--desde`) o extraer por tramos.
- No hay CDC en caliente ni outbox: es extracción por lotes, como pide la spec.
- La carga histórica usa el mismo camino con `corteDesde = null`; el corte
  inicial/incremental lo documenta B en `warehouse.md` (E2-4).

## 8. Recorrido de un registro (R8)

Ejemplo con una cita que la API crea y después cancela:

1. La API escribe en `"Cita"` dentro de una transacción; la migración 08 sube
   `"version"` (1 → 2) y `"actualizadoEn"` cambia.
2. El extractor toma `LOCK TABLE "Cita" IN SHARE MODE`, fija
   `hasta = clock_timestamp()` y pide la ventana
   `(actualizadoEn, id) > cursor AND (actualizadoEn, id) <= (hasta, ffff…)`.
   La cancelación entra en el lote aunque haya confirmado tarde.
3. La fila queda en `citas.parquet`; el lote se cierra con `_MANIFEST.json`
   (`filas`, `sha256`, `corteDesde/Hasta`) y el checkpoint avanza al máximo real
   leído, no al `hasta` pedido.
4. Cristian valida y deduplica por `(clinica_id, cita_id, version)`, publica
   `hecho_cita` con `version_aplicada = 2`; Matías cuenta ese estado en el
   indicador. El recorrido se explica leyendo solo este documento y los
   contratos E0; no hace falta tocar sus módulos.

Lo que defiende Elías: el corte no pierde confirmaciones tardías, el manifiesto
es el contrato del lote y el checkpoint es independiente del estado de
publicación.

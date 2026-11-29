# Roadmap

Lo que falta, lo más importante primero. Al terminar algo se quita de aquí y
pasa a `FEATURES.md`. Enunciado: [`spec.md`](../../spec.md). Presupuesto: ~100 líneas.

## Antes de escribir el pipeline

| Tarea | Estado |
|-------|--------|
| Compose base del docente (Spark, Metastore, Thrift, Superset): pedirlo en Discord | pendiente |
| Fechas de entrega y defensa (Discord) | pendiente |
| Reparto del trabajo entre los tres | lo propone Matías |
| Tag o commit de la Etapa 1 | pendiente |

## Decisiones de diseño sin cerrar

Bloquean el código. Las cierra Matías con Elías y Cristian.

| Decisión | Propuesta |
|----------|-----------|
| Versión por cita en el OLTP | `version bigint` en `Cita`, +1 en el trigger de `actualizadoEn`, misma transacción |
| Corte incremental | Candado `SHARE`, cursor `(actualizadoEn, id)`; punto de control de extracción y estado de aplicación separados |
| Publicación de particiones | Hecho por mes de `inicio`; reescritura en staging y archivo puntero de generación |

Respaldo de la propuesta de corte: `TestE2_2_ConfirmacionTardiaQuedaPorDebajoDelMaximo`.

## Requisitos (prueba esperada → estado)

| Req. | Qué | Prueba que lo demuestra | Estado |
|------|-----|-------------------------|--------|
| E2-1 | Esquema de extracción y versión por cita | `TestE2_1_*` (fuente hecha); versión pendiente | parcial |
| E2-2 | Incremental con punto de control | Corte con empates y confirmación tardía | pendiente |
| E2-3 | Lotes crudos con manifiesto | Archivo incompleto no cuenta como lote | pendiente |
| E2-4 | Carga histórica e incremental sin huecos | Fila en ambas cargas = un hecho | pendiente |
| E2-5 | PySpark, validación, dedup, cuarentena | Contra `etapa2/control/esperado.json` | pendiente |
| E2-6 | DAG de Airflow | Falla propaga, reproceso por parámetro | pendiente |
| E2-7 | Estrella en Parquet y Metastore | Consulta por nombre en sesión nueva | pendiente |
| E2-8 | Idempotencia y publicación por partición | Lote repetido; corte a mitad de publicar | pendiente |
| E2-9 | Cuatro indicadores y dashboard | Esperados del control; inspección visual | pendiente |
| E2-10 | Aislamiento por clínica en Superset | Cuenta de clínica no ve otra, ni con parámetros ni en caché | pendiente |
| E2-11 | `docker compose up --build -d` único | Instalación limpia y reinicio | pendiente |
| E2-12 | Optimización medida | ≥3 corridas por variante, mismo resultado | pendiente |
| SCD2 | Profesional con historia | Esperado `scd2` del control | pendiente |

## Aceptación (CA1–CA8)

CA1 instalación y persistencia · CA2 API → pipeline y reprogramación · CA3 duplicados y lote
repetido · CA4 cortes en extracción, tarea y publicación · CA5 cuarentena y versión atrasada ·
CA6 indicadores contra el control · CA7 aislamiento · CA8 regresiones de Etapa 1 y
optimización. Todas pendientes; CA8 (Etapa 1) hoy en verde.

## Decisiones pendientes de la auditoría (2026-11-28)

Lo implementado en esta ronda ya está en `FEATURES.md`. Quedan solo trade-offs conscientes:

- Globals `Set*Store` a nivel de paquete: se mantienen para pruebas de handler ligeras sin cablear el router completo.
- `directAccessGrantsEnabled: true` en el realm de desarrollo: necesario para CLI, smoke y colecciones `.http` (no es el modelo de producción).
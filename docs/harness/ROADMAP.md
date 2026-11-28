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

Hallazgos documentados; no implementados (cambian Etapa 1 o requieren acuerdo del equipo).

- RF17 «solo propio» en citas/horarios/agenda usa roles del JWT pero RLS hace `SET ROLE` con el rol de BD; un token con roles de más podría saltarse el chequeo → derivar permiso de `Usuario.rolCodigo`.
- JWT sin validar `aud`/`azp`; si falla el refresh de JWKS se conserva caché vieja.
- RF1/RF2 usan admin del realm `master` de Keycloak → cuenta de servicio con roles mínimos de `realm-management`.
- Cliente del realm permisivo (público, grants directos, `redirect`/`webOrigins` `*`) → aceptable solo en desarrollo.
- I3 TOCTOU: `validarCitaEnHorario` sin bloqueos; un bloqueo u horario concurrente puede ganar la carrera → advisory lock por (clínica, profesional) o `SERIALIZABLE`.
- Acortar `HorarioAtencion` no revalida citas `reservada`; `Bloqueo` permite solapes (sin `EXCLUDE`).
- `GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA app` (03_rls.sql:58) → conceder función por función.
- Globals `Set*Store` a nivel de paquete; archivos grandes (`disponibilidad.go`, `pacientes.go`); mapeo JSON de errores duplicado; cinco imports cruzados en allowlist → inyectar funciones.
- Índice redundante `AgendaVersionProfesionalIdx`; sin healthcheck del servicio API en compose; Swagger con `GIN_MODE=debug` por defecto.

## Vigilar

- Hay código Go sin pasar por `gofmt` (41 archivos, incluido el refactor). Formatear cuando nadie
  tenga cambios abiertos.

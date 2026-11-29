---
name: cache-disponibilidad
description: Reglas de la caché de disponibilidad en MediCitas (I7/I8): cuándo se invalida, cómo se valida contra AgendaVersion y qué hacer cuando Redis falla.
---

# Caché de disponibilidad (I7 / I8)

## Idea

La caché de RF7 es una **optimización**: PostgreSQL sigue siendo la fuente
de verdad. Redis guarda snapshots de disponibilidad por
`(clínica, profesional, servicio, fecha, paso)` y un **epoch** por agenda
`(clínica, profesional)`.

## Invalidación

El alcance es la agenda: cuando cambia un horario, un bloqueo, un servicio o
un profesional, se publica un epoch nuevo y quedan inalcanzables todas las
entradas de datos de esa agenda (cualquier servicio, fecha o paso).

```go
// en el módulo que muta la agenda, tras COMMIT
if err := availabilitycache.InvalidateAgenda(ctx, clinica, profesionalID); err != nil {
    availabilitycache.LogInvalidationFailure(err)
}
```

Reglas:

- La invalidación ocurre **después** del COMMIT: si PostgreSQL rechazó la
  mutación, no se invalida nada.
- Si Redis falla, la respuesta HTTP sigue reflejando el **éxito** de la
  mutación (la BD es la fuente de verdad); el fallo se registra en logs con
  `LogInvalidationFailure`.
- La invalidación se desacopla de la cancelación del cliente
  (`context.WithoutCancel`): si el cliente se desconecta tras el COMMIT, la
  invalidación se intenta igual.
- El módulo de catálogo no importa al de disponibilidad: inyecta su
  listador (`disponibilidad.SetProfesionalesPorService`) desde el arranque.

## Validación de cada HIT (I8)

Cada acierto se valida contra la versión autoritativa de la agenda
(`"AgendaVersion"`, mantenida por triggers). Si la versión cambió, el
snapshot se recalcula. Por eso un cambio hecho **por SQL directo** también
invalida la caché (es lo que comprueban las pruebas de integración).

## Cuando Redis no está

- Arranque: `disponibilidad.NewCacheFromEnv` distingue configuración
  inválida (error de despliegue → `log.Fatalf`) de una caída (se deshabilita
  la caché y la API sigue calculando desde PostgreSQL).
- Con la caché deshabilitada, `disponibilidad.Cache()` devuelve `nil` y los
  handlers de RF7 calculan directo desde la BD.

## Pruebas

| Prueba | Qué comprueba |
|--------|---------------|
| `TestIntegrationRF5InvalidaCache` / `TestIntegrationRF6InvalidaCache` | El handler de agenda publica epoch nuevo |
| `TestIntegrationRF3DuracionInvalidaMultiplesProfesionales` | Un cambio de servicio invalida las agendas afectadas |
| `TestIntegrationRF7Cache_AgendaChangeInvalidatesHit` | El HIT se invalida por cambio de versión |
| `TestIntegrationRF7Cache_CitaReservadaInvalidaSnapshot` | Reservar libera el espacio (I7) |
| `TestInvalidarDisponibilidadSinCacheEsNoOp` | Sin caché, invalidar no falla |

Para probar contra Redis real se usa `internal/testsupport/rediscache`
(prefijo propio, limpieza con SCAN+DEL; nunca `FLUSHDB`).

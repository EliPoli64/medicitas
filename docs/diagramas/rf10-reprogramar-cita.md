# RF10 — Reprogramación de cita

Módulo: `api/internal/citas` · Pruebas:
`TestIntegrationRF10a13CicloCita`, `TestAgendaVersionCitaReprogramacionIncrementa`.

```mermaid
sequenceDiagram
    autonumber
    participant R as Recepcionista
    participant API as API (citas)
    participant DB as PostgreSQL
    participant C as Redis

    R->>API: POST /citas/:id/reprogramar {inicio, profesionalId?, servicioId?}
    API->>DB: BEGIN
    API->>DB: SELECT "Cita" FOR UPDATE (clínica del token)
    DB-->>API: cita original (estado, profesional, servicio)
    API->>DB: SELECT app."reprogramarCita"(...)  -- función transaccional
    Note over DB: actualiza el origen a 'reprogramada'<br/>y crea la nueva 'reservada' con citaOrigenId
    alt la nueva cita choca con otra vigente
        DB-->>API: 23P01 / error de la función
        API->>DB: ROLLBACK
        API-->>R: 409 no se puede reprogramar
    else la nueva cita es válida
        DB-->>API: COMMIT (origen reprogramada + nueva reservada, enlazadas)
        API->>C: availabilitycache.InvalidateAgenda(clinica, profesional)
        API-->>R: 200 {citaAnteriorId, cita}
    end
```

## Decisiones

- **Atomicidad:** la reprogramación se hace en la función
  `app."reprogramarCita"`, dentro de la misma transacción que el `UPDATE`
  del origen. Nunca queda una cita reprogramada sin su nueva cita.
- **El origen no se borra:** pasa a `reprogramada` y conserva
  `citaOrigenId`/`citaOrigenId` inverso. El historial (RF16) muestra las dos.
- **Duraciones:** la nueva cita hereda la duración del servicio (I4); el
  cliente no puede cambiarla.
- **Caché:** se invalidan las agendas de los profesionales afectados (el
  original y, si cambió, el nuevo).

## Estados posibles

| Desde | Hacia | Regla |
|-------|-------|-------|
| `reservada` | `reprogramada` | RF10 |
| `reservada` | `cancelada` | RF11 |
| `reservada` | `atendida` / `ausente` | RF12 (solo si `now() >= inicio`) |
| `atendida` | — | No admite más transiciones (RF13) |

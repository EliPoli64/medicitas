# RF9 — Reserva de cita (y carrera por el último espacio)

El flujo que responde a la pregunta rectora de la defensa: *dos recepcionistas
reservan el último espacio exactamente al mismo tiempo; ¿qué hace el sistema,
por qué y cómo se demuestra?*

Módulo: `api/internal/citas` · Pruebas:
`TestIntegrationRF9CarreraUnaGanadora`, `TestIntegrationRF9ReservarCita`.

```mermaid
sequenceDiagram
    autonumber
    participant R as Recepcionista
    participant API as API (citas)
    participant K as Keycloak
    participant DB as PostgreSQL
    participant C as Redis

    R->>API: POST /citas {pacienteId, profesionalId, servicioId, inicio}
    API->>API: authRequired() → valida JWT (JWKS)
    API->>DB: SELECT "Usuario" WHERE idpSub = sub
    DB-->>API: usuario + clinicaId (tenant, I5)
    API->>DB: SET ROLE <perfil> + app.clinica_id
    API->>API: secure(OpReservarReprogramarCancelar) → permiso RF17

    API->>DB: BEGIN
    API->>DB: INSERT "Cita" (duracionMinutos = la del servicio, I4)
    Note over DB: EXCLUDE GiST: no solapa con otra cita<br/>reservada del profesional (I1) ni del paciente (I2)
    alt hay solape
        DB-->>API: SQLSTATE 23P01
        API->>DB: ROLLBACK
        API-->>R: 409 la cita se solapa
    else el espacio sigue libre
        DB-->>API: COMMIT (cita reservada)
        API->>C: availabilitycache.InvalidateAgenda(clinica, profesional)
        Note over API,C: si Redis falla, la cita sigue reservada:<br/>se registra el fallo y la respuesta no cambia
        API-->>R: 201 cita creada
    end
```

## Por qué exactamente una gana

`READ COMMITTED` + la exclusión `CitaProfesionalSinSolape`: PostgreSQL
serializa la comprobación del índice GiST dentro del `INSERT`. Cuando dos
transacciones concurrentes intentan escribir la misma franja, una gana el
`INSERT` y la otra recibe `23P01`, que la API traduce a `409`. No hay
"last write wins" ni citas duplicadas.

## Qué pasa con la caché

La invalidación ocurre **después** del `COMMIT`: si la base de datos
rechazó la reserva, no se invalida nada. Si la invalidación falla (Redis
caído), la cita **ya está reservada** y la respuesta sigue siendo `201`: el
fallo de caché se registra, no se convierte en un fallo de la mutación
(invariante I7).

## Cómo se demuestra

| Prueba | Qué comprueba |
|--------|---------------|
| `TestIntegrationRF9CarreraUnaGanadora` | Varios clientes concurrentes compiten por el último espacio: sale **exactamente una** reserva concedida, sin duplicados ni violación de I1 |
| `TestIntegrationRF9ReservarCita` | Reserva normal y traducción de solapes |
| `TestIntegrationRF9I8ConsultarReservarConsultar` | El espacio reservado desaparece de la disponibilidad (I7) |
| `TestIntegrationI2PacienteSinSolape` | El paciente tampoco puede solaparse (I2) |

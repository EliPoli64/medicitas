# RF7 / I8 — Disponibilidad con caché en Redis

Módulo: `api/internal/disponibilidad` · Pruebas:
`TestIntegrationRF7Cache_AgendaChangeInvalidatesHit`,
`TestIntegrationRF7Cache_CitaReservadaInvalidaSnapshot`.

```mermaid
sequenceDiagram
    autonumber
    participant R as Receptor
    participant API as API (disponibilidad)
    participant C as Redis
    participant DB as PostgreSQL

    R->>API: GET /profesionales/:id/disponibilidad?fecha&servicioId
    API->>C: GET epoch (clinica, profesional)

    alt no hay epoch (agenda nunca consultada)
        C-->>API: MISS
        API->>DB: calcular espacios (horarios − bloqueos − citas)
        API->>C: SET epoch (nuevo)
        API->>C: SET snapshot (con el epoch)
        API-->>R: 200 espacios
    else hay epoch
        C-->>API: epoch
        API->>DB: SELECT "AgendaVersion" (versión autoritativa)
        alt la versión cambió desde el snapshot
            DB-->>API: versión distinta
            API->>DB: recalcular espacios
            API->>C: SET snapshot (nuevo epoch)
            API-->>R: 200 espacios
        else la versión es la misma
            DB-->>API: versión igual
            API->>C: GET snapshot
            alt el snapshot existe
                C-->>API: snapshot
                API-->>R: 200 espacios (HIT)
            else el snapshot no existe (epoch nuevo)
                C-->>API: MISS
                API->>DB: calcular espacios
                API->>C: SET snapshot
                API-->>R: 200 espacios
            end
        end
    end
```

## Invalidación (I7)

Cuando una mutación cambia la agenda (horario, bloqueo, servicio,
profesional, reserva, cancelación), la API publica un **epoch nuevo** para
`(clínica, profesional)`:

```mermaid
sequenceDiagram
    autonumber
    participant API as API (dominio que muta)
    participant DB as PostgreSQL
    participant C as Redis

    API->>DB: BEGIN ... COMMIT (la mutación ya está confirmada)
    API->>C: SET epoch nuevo (invalida todas las claves de esa agenda)
    Note over API,C: si Redis falla: la mutación sigue confirmada;<br/>se registra el fallo y la respuesta no cambia
```

- El alcance es la **agenda**: quedan inalcanzables todas las entradas de
  datos de esa clínica y profesional, sin importar servicio, fecha o paso.
- La invalidación se ejecuta **después** del `COMMIT`: si la base de datos
  rechazó el cambio, no se invalida nada.
- Se desacopla de la cancelación del cliente (`context.WithoutCancel`): si
  el cliente se desconecta tras el `COMMIT`, la invalidación se intenta
  igual.

## Por qué la versión autoritativa (I8)

El epoch de Redis se invalida desde la API, pero un cambio hecho **por SQL
directo** (o por otra vía) no pasa por la API. Por eso cada acierto se
valida contra `"AgendaVersion"`, una fila que mantienen los triggers de la
base de datos: si la versión cambió, el snapshot se recalcula. Así la caché
nunca contradice a PostgreSQL (I8).

## Cuando Redis no está

- **Al arrancar:** si Redis no responde, la caché se deshabilita y la API
  calcula siempre desde PostgreSQL (una configuración inválida sí es un
  error de despliegue).
- **En caliente:** una caída de Redis degrada el servicio, no lo rompe: las
  invalidaciones fallan, se registran en logs y las consultas siguen
  answered desde la base de datos.

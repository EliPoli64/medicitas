# RF15 + RF18 — Nota clínica y su rastro en bitácora

Módulo: `api/internal/notas` · Inserción RF18: `api/internal/platform/audit` ·
Consulta RF19: `api/internal/auditoria` · Pruebas:
`TestIntegrationRF15RF18RF19NotasBitacora`.

```mermaid
sequenceDiagram
    autonumber
    participant P as Profesional
    participant API as API (notas)
    participant DB as PostgreSQL
    participant B as Bitácora ("Auditoria")

    P->>API: POST /citas/:id/nota {contenido}
    API->>API: secure(OpNotaClinica) → solo profesional
    API->>DB: SELECT "Cita" (profesional de la cita, estado)
    alt la cita no es del profesional / no está atendida / ya tiene nota
        DB-->>API: conflicto
        API-->>P: 403 / 409
    else la cita es válida
        API->>DB: BEGIN
        API->>DB: INSERT "NotaClinica"
        API->>B: platform/audit.Insert (misma transacción → "Auditoria")
        Note over DB,B: el rastro va en la misma transacción:<br/>o quedan nota y rastro, o ninguno
        API->>DB: COMMIT
        API-->>P: 201 nota creada
    end

    P->>API: GET /citas/:id/nota
    API->>DB: SELECT "NotaClinica"
    API->>B: platform/audit.Insert (lectura)
    alt el rastro falla
        B-->>API: error
        API-->>P: 500 sin entregar el dato
    else el rastro se confirmó
        API-->>P: 200 nota
    end
```

## Decisiones

- **Fail-closed.** En la lectura, si el `INSERT` de auditoría falla, la API
  **no** entrega la nota: sin rastro no se sirve el dato. Es la diferencia
  entre auditar "lo que se puede" y auditar "lo que se entregó".
- **Escritura atómica.** El evento de la escritura se inserta con el mismo
  `*sql.Tx` que la nota: no hay notas sin rastro.
- **La nota es la del profesional de la cita.** La FK compuesta
  `(clinicaId, citaId, profesionalId)` lo garantiza en el motor, no solo en
  el handler.
- **Una nota por cita.** `UNIQUE (clinicaId, citaId)`: un segundo `POST`
  responde `409`.
- **Metadata sin contenido.** La bitácora guarda el tipo de entidad, el ids y
  el `requestId`; **nunca** el texto de la nota ni el valor del contacto.

## Variante: lectura de datos de contacto

`GET /pacientes/:id` sigue el mismo patrón: la lectura del paciente se
registra antes de responder, y sin rastro no se sirve el dato
(`TestGetPacienteSinRastroNoSirve`).

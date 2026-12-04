# Contrato — Notas clínicas (RF15)

Módulo: `api/internal/notas` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/notas.http`](../http/notas.http)

**Permiso (matriz RF17):** solo `profesional` — operación `NotaClinica`, y
solo sobre la cita que él atendió.

Es el dato más sensible del sistema: el historial de citas (RF16) **no** lo
expone.

---

## `POST /citas/:id/nota`

**Entrada:** `contenido` (obligatorio, no vacío).

Condiciones que debe cumplir la cita:

- el profesional del token es el que la atendió (`profesionalId` de la cita),
- la cita está en estado `atendida`,
- la cita no tiene nota previa (una sola nota por cita).

```json
{
  "clinicaIdentificador": "clinica-norte",
  "nota": {
    "id": "…", "citaId": "…", "profesionalId": "…",
    "contenido": "Evolución favorable…", "creadoEn": "…"
  }
}
```

| Código | Cuándo |
|--------|--------|
| `201` | Nota creada |
| `400` | Contenido vacío |
| `401` / `403` | Token ausente, o no es profesional / la cita es de otro |
| `404` | La cita no es de la clínica (I5) |
| `409` | La cita no está atendida o ya tiene nota |

> La escritura de la nota y su evento de bitácora ocurren en la **misma
> transacción**: o queda la nota con su rastro, o no queda ninguna de las dos.

## `GET /citas/:id/nota`

| Código | Cuándo |
|--------|--------|
| `200` | Nota de la cita |
| `401` / `403` | Token ausente, o no es profesional / la cita es de otro |
| `404` | La cita no es de la clínica |

> La lectura queda registrada en la bitácora (RF18): sin rastro, el dato no
> se sirve.

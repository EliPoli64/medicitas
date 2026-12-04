# Contrato — Agenda del profesional (RF5, RF6)

Módulo: `api/internal/agenda` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/agenda.http`](../http/agenda.http)

**Permiso (matriz RF17):** `adm-clinica` (toda la clínica) o `profesional`
(solo su propio `"Profesional"`) — operación `HorariosBloqueos`.

El tenant sale de la base de datos (I5); `?clinicaId=` se ignora.

---

## `GET /profesionales/:id/horarios` (RF5)

```json
{
  "clinicaIdentificador": "clinica-norte",
  "profesionalId": "p1",
  "horarios": [
    { "id": "…", "profesionalId": "p1", "diaSemana": 1,
      "horaInicio": "09:00:00", "horaFin": "12:00:00",
      "vigenteDesde": "2026-01-01", "vigenteHasta": null, "activo": true }
  ]
}
```

`diaSemana` es ISO: **1 = lunes … 7 = domingo**. Las horas son locales de la
clínica.

| Código | Cuándo |
|--------|--------|
| `200` | Horarios del profesional |
| `403` | El profesional no puede ver la agenda de otro |
| `404` | El profesional no existe en la clínica |

## `POST /profesionales/:id/horarios` (RF5)

**Entrada:** `diaSemana`, `horaInicio`, `horaFin` y, opcionalmente,
`vigenteDesde` / `vigenteHasta`.

| Código | Cuándo |
|--------|--------|
| `201` | Horario creado |
| `400` | Datos inválidos (rango de horas, vigencia) |
| `403` | Sin permiso sobre ese profesional |
| `409` | El horario se solapa con otro activo del mismo profesional |

> Tras el COMMIT se invalida la caché de disponibilidad de esa agenda.

## `PATCH /horarios/:id` (RF5)

Actualiza el rango de horas, la vigencia o `activo` (baja lógica).

| Código | Cuándo |
|--------|--------|
| `200` | Horario actualizado |
| `400` | Datos inválidos |
| `404` | El horario no pertenece a la clínica |
| `409` | El horario se solapa con otro, o el cambio deja citas `reservada` futuras fuera de la franja |

## `GET /profesionales/:id/bloqueos` (RF6)

Lista los bloqueos del profesional, opcionalmente acotados por `desde` y
`hasta` (RFC 3339).

## `POST /profesionales/:id/bloqueos` (RF6)

**Entrada:** `inicio`, `fin` y `motivo` (instantes RFC 3339).

La respuesta `201` incluye el bloqueo creado y los **conflictos**: citas en
estado `reservada` que chocan con el bloqueo. **No se cancelan**.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "bloqueo": { "id": "…", "profesionalId": "p1", "inicio": "…", "fin": "…", "motivo": "Vacaciones" },
  "conflictos": [ { "id": "…", "inicio": "…", "fin": "…" } ]
}
```

| Código | Cuándo |
|--------|--------|
| `201` | Bloqueo creado (con conflictos si los hay) |
| `400` | Rango inválido o motivo vacío |
| `403` | Sin permiso sobre ese profesional |
| `409` | El bloqueo se solapa con otro del mismo profesional |

## `DELETE /bloqueos/:id` (RF6)

| Código | Cuándo |
|--------|--------|
| `204` | Bloqueo eliminado |
| `403` | Sin permiso sobre ese profesional |
| `404` | El bloqueo no pertenece a la clínica |

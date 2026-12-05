# Contrato — Ciclo de la cita (RF9–RF13)

Módulo: `api/internal/citas` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/citas.http`](../http/citas.http)

El tenant sale de la base de datos (I5). **No** se acepta duración del
cliente (I4).

---

## `POST /citas` (RF9)

**Permiso:** `adm-clinica`, `recepcion` — operación
`ReservarReprogramarCancelar`.

**Entrada:** `pacienteId`, `profesionalId`, `servicioId`, `inicio`.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "cita": {
    "id": "…", "pacienteId": "…", "profesionalId": "…", "servicioId": "…",
    "inicio": "2026-11-20T14:00:00Z", "duracionMinutos": 30,
    "fin": "2026-11-20T14:30:00Z", "estado": "reservada",
    "canceladaEn": null, "motivoCancelacion": null, "citaOrigenId": null
  }
}
```

| Código | Cuándo |
|--------|--------|
| `201` | Cita reservada |
| `400` | Datos inválidos, o la cita cae fuera de horario o dentro de un bloqueo (I3) |
| `401` / `403` | Token ausente o sin permiso |
| `409` | La cita se solapa con otra vigente del profesional (I1) o del paciente (I2) |

> **Concurrencia (RF9):** `READ COMMITTED` + `EXCLUDE` GiST: cuando dos
> clientes compiten por el último espacio, **exactamente una** reserva se
> concede (la otra recibe `409`).

## `POST /citas/:id/reprogramar` (RF10)

**Permiso:** `adm-clinica`, `recepcion`.

**Entrada:** `inicio` (obligatorio) y, opcionalmente, `profesionalId` y
`servicioId`.

La cita original pasa a `reprogramada` y la nueva queda `reservada` y
enlazada con `citaOrigenId`, todo en una transacción
(`app."reprogramarCita"`).

```json
{
  "clinicaIdentificador": "clinica-norte",
  "citaAnteriorId": "…",
  "cita": { … }
}
```

| Código | Cuándo |
|--------|--------|
| `200` | Cita reprogramada |
| `400` | Datos inválidos o transición ilegal |
| `404` | La cita no es de la clínica |
| `409` | La nueva fecha se solapa con otra cita vigente |

## `POST /citas/:id/cancelar` (RF11)

**Permiso:** `adm-clinica`, `recepcion`.

**Entrada:** `motivo` (obligatorio). La base de datos registra el usuario y
la fecha de cancelación.

| Código | Cuándo |
|--------|--------|
| `200` | Cita cancelada |
| `400` | Motivo vacío o transición ilegal (RF13) |
| `404` | La cita no es de la clínica |

## `POST /citas/:id/desenlace` (RF12)

**Permiso:** `adm-clinica`, `recepcion`, `profesional` (solo sus propias
citas) — operación `RegistrarDesenlace`.

**Entrada:** `estado` = `atendida` | `ausente`. Solo es posible si
`now() >= inicio`.

| Código | Cuándo |
|--------|--------|
| `200` | Desenlace registrado |
| `400` | Estado inválido o transición ilegal (RF13) |
| `403` | La cita es de otro profesional |
| `404` | La cita no es de la clínica |

> Tras cada mutación se invalida la caché de disponibilidad (I7/I8): el
> espacio liberado o tomado deja de servirse de inmediato.

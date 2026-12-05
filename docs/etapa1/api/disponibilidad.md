# Contrato — Disponibilidad (RF7, RF8)

Módulo: `api/internal/disponibilidad` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/disponibilidad.http`](../http/disponibilidad.http)

**Permiso (matriz RF17):** `adm-clinica`, `recepcion`, `profesional` —
operación `ConsultarDisponibilidad`.

El tenant sale de la base de datos (I5); `?clinicaId=` se ignora. La duración
la fija el servicio (I4): el cliente no la envía.

---

## `GET /profesionales/:id/disponibilidad` (RF7)

**Query:** `fecha` (`YYYY-MM-DD`, obligatorio), `servicioId` (obligatorio) y
`pasoMinutos` (opcional, 5–120, por defecto 30).

Devuelve los **espacios del día**: horario vigente − bloqueos − citas
vigentes, en una rejilla de `pasoMinutos`. Cada espacio cabe entero en el
bloque de horario.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "profesionalId": "p1",
  "servicioId": "s1",
  "fecha": "2026-11-20",
  "duracionMinutos": 30,
  "pasoMinutos": 30,
  "espacios": [
    { "inicio": "2026-11-20T09:00:00Z", "fin": "2026-11-20T09:30:00Z",
      "horaLocal": "09:00:00-06:00" }
  ]
}
```

| Código | Cuándo |
|--------|--------|
| `200` | Espacios del día |
| `400` | Parámetros, servicio o profesional inactivo, o profesional sin el servicio |
| `404` | El profesional no es de la clínica |

> **Caché (I8):** la respuesta se sirve desde Redis cuando está disponible y
> se valida contra la versión autoritativa de la agenda (`"AgendaVersion"`).
> Si Redis no está, el cálculo sale de PostgreSQL.

## `GET /servicios/:id/disponibilidad` (RF8)

**Query:** `desde` y `hasta` (YYYY-MM-DD, obligatorios; rango máximo de 62
días) y `pasoMinutos` (opcional).

Devuelve, **por fecha**, los profesionales habilitados para el servicio y
sus espacios. Solo aparecen las fechas con disponibilidad.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "servicioId": "s1",
  "zonaHoraria": "America/Costa_Rica",
  "duracionMinutos": 30,
  "pasoMinutos": 30,
  "fechas": [
    { "fecha": "2026-11-20",
      "profesionales": [ { "profesionalId": "p1", "espacios": [ … ] } ] }
  ]
}
```

| Código | Cuándo |
|--------|--------|
| `200` | Disponibilidad del rango |
| `400` | Rango inválido o demasiado largo |
| `404` | El servicio no es de la clínica |

Modelo de cálculo, contrato completo y **justificación de índices con planes
de ejecución**: [`docs/etapa1/disponibilidad.md`](../disponibilidad.md).

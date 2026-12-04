# Contrato — Operación diaria (RF20, RF21)

Módulo: `api/internal/operacion` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/operacion.http`](../http/operacion.http)

**Permiso (extensión documentada de la matriz RF17):** `adm-clinica`,
`recepcion`, `profesional` (solo sus propias citas) — operaciones
`AgendaDia` y `ConteoCitas`.

El tenant sale de la base de datos (I5); `?clinicaId=` se ignora. El día y el
rango se calculan en la `zonaHoraria` de la clínica, **no** en UTC a ciegas.

---

## `GET /agenda` (RF20)

**Query:** `fecha` (`YYYY-MM-DD`, obligatorio) y `profesionalId` (opcional).

Citas con `inicio` en ese día calendario, con paciente y servicio.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "fecha": "2026-11-20",
  "zonaHoraria": "America/Costa_Rica",
  "profesionalId": null,
  "citas": [
    { "id": "…", "inicio": "…", "fin": "…", "estado": "reservada",
      "pacienteId": "…", "pacienteNombre": "Ana",
      "servicioId": "…", "servicioNombre": "Consulta", "profesionalId": "…" }
  ]
}
```

| Código | Cuándo |
|--------|--------|
| `200` | Agenda del día |
| `400` | `fecha` inválida |
| `403` | Se pidió la agenda de otro profesional |

> Un profesional sin `profesionalId` ve solo su propia agenda; si envía el id
> de otro, responde `403`.

## `GET /citas/resumen` (RF21)

**Query:** `desde` y `hasta` (`YYYY-MM-DD`, obligatorios) y `profesionalId`
(opcional).

Conteo por cada estado de `"EstadoCita"` (`reservada`, `atendida`,
`ausente`, `cancelada`, `reprogramada`) más el total. Los estados sin citas
aparecen con `0`.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "desde": "2026-11-01",
  "hasta": "2026-11-30",
  "porEstado": { "reservada": 3, "atendida": 1, "ausente": 0,
                 "cancelada": 1, "reprogramada": 0 },
  "total": 5
}
```

| Código | Cuándo |
|--------|--------|
| `200` | Conteo por estado |
| `400` | Rango inválido |
| `403` | Se pidieron las citas de otro profesional |

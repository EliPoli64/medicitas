# Contrato — Catálogo de la clínica (RF3, RF4)

Módulo: `api/internal/catalogo` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/catalogo.http`](../http/catalogo.http)

**Permiso (matriz RF17):** solo `adm-clinica` — operación `GestionCatalogo`.

---

## `GET /especialidades` (RF3)

Catálogo **global** de especialidades (no depende de la clínica).

```json
{ "especialidades": [ { "id": "…", "codigo": "cardio", "nombre": "Cardiología", "activo": true } ] }
```

## `GET /servicios` (RF3)

Servicios de la clínica del token.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "servicios": [
    { "id": "…", "nombre": "Consulta", "duracionMinutos": 30,
      "especialidadId": "…", "activo": true }
  ]
}
```

## `POST /servicios` (RF3)

**Entrada:** `nombre`, `duracionMinutos` (1–1440) y `especialidadId`.

`duracionMinutos` define el tamaño del espacio en la agenda (invariante I4):
el cliente nunca envía la duración de una cita.

| Código | Cuándo |
|--------|--------|
| `201` | Servicio creado |
| `400` | Campos o especialidad inválida |
| `409` | Nombre duplicado en la clínica |

## `PATCH /servicios/:id` (RF3)

Actualiza `nombre`, `duracionMinutos` y/o `activo` (baja lógica).

| Código | Cuándo |
|--------|--------|
| `200` | Servicio actualizado |
| `400` | Datos inválidos |
| `404` | El servicio no pertenece a la clínica |

> Un cambio de duración o de estado del servicio invalida la caché de
> disponibilidad de los profesionales que lo atienden (I8).

## `GET /profesionales` (RF4)

Profesionales de la clínica con sus servicios habilitados.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "profesionales": [
    { "id": "…", "usuarioId": "…", "especialidadId": "…", "activo": true,
      "servicios": [ { "id": "…", "nombre": "Consulta", "duracionMinutos": 30 } ] }
  ]
}
```

## `POST /profesionales` (RF4)

**Entrada:** `usuarioId` y `especialidadId`.

| Código | Cuándo |
|--------|--------|
| `201` | Profesional registrado |
| `400` | Usuario sin rol profesional activo, o especialidad inválida |
| `409` | El usuario ya está registrado como profesional |

## `PATCH /profesionales/:id` (RF4)

Cambia `activo` (baja lógica) y/o `especialidadId`. Debe venir al menos uno.

**Entrada:**

```json
{ "activo": true, "especialidadId": "…" }
```

Al cambiar la especialidad se eliminan las asociaciones a servicios que
dejaban de corresponder; las que ya coinciden se conservan. Las citas creadas
antes del cambio mantienen su servicio y su especialidad histórica (SCD2).

| Código | Cuándo |
|--------|--------|
| `200` | Profesional actualizado |
| `400` | Cuerpo vacío, `especialidadId` vacío o especialidad inexistente/inactiva |
| `404` | El profesional no pertenece a la clínica |

> Un cambio de estado, de especialidad o de servicios habilitados invalida la
> caché de disponibilidad del profesional (I8).

## `PUT /profesionales/:id/servicios` (RF4)

Reemplaza el conjunto de servicios habilitados, en una sola transacción.

**Entrada:** `servicioIds` (array). Cada servicio debe corresponder a la
especialidad del profesional.

| Código | Cuándo |
|--------|--------|
| `200` | Servicios reemplazados |
| `400` | Servicio inexistente o de otra especialidad |
| `404` | El profesional no pertenece a la clínica |

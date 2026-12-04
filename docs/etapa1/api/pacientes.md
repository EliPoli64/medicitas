# Contrato — Pacientes, contactos e historial (RF14, RF16)

Módulo: `api/internal/pacientes` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/pacientes.http`](../http/pacientes.http)

El tenant sale de la base de datos (I5); `?clinicaId=` se ignora.

---

## `GET /pacientes` (RF14)

**Permiso:** `adm-clinica`, `recepcion`, `profesional` — operación
`PacientesLectura`. Lista solo los pacientes **activos** de la clínica.

```json
{
  "clinicaIdentificador": "clinica-norte",
  "pacientes": [
    { "id": "…", "identificacion": "1-1", "nombre": "Ana",
      "fechaNacimiento": "1990-01-01", "activo": true, "contactos": [ … ] }
  ]
}
```

## `GET /pacientes/:id` (RF14)

**Permiso:** `adm-clinica`, `recepcion`, `profesional`.

| Código | Cuándo |
|--------|--------|
| `200` | Paciente con sus contactos |
| `403` | Sin permiso de lectura |
| `404` | El paciente no es de la clínica |

> La lectura se registra en la bitácora (RF18). Si el registro del rastro
> falla, la API **no** entrega el dato (fail-closed).

## `POST /pacientes` (RF14)

**Permiso:** `adm-clinica`, `recepcion` — operación `PacientesEscritura`.

**Entrada:** `identificacion`, `nombre`, `fechaNacimiento` y `contactos`
(opcional).

| Código | Cuándo |
|--------|--------|
| `201` | Paciente creado |
| `400` | Datos inválidos |
| `403` | Sin permiso de escritura |

## `PATCH /pacientes/:id` (RF14)

**Permiso:** `adm-clinica`, `recepcion`.

Actualiza `nombre`, `fechaNacimiento` y/o `activo` (baja lógica).

| Código | Cuándo |
|--------|--------|
| `200` | Paciente actualizado |
| `400` | Datos inválidos |
| `404` | El paciente no es de la clínica |

## `POST /pacientes/:id/contactos` (RF14)

**Permiso:** `adm-clinica`, `recepcion`.

**Entrada:** `tipoCodigo` (`telefono` | `email` | `direccion`), `valor` y
`esPrincipal` (opcional).

| Código | Cuándo |
|--------|--------|
| `201` | Contacto creado |
| `400` | Tipo o valor inválido |
| `404` | El paciente no es de la clínica |

> Solo un contacto principal por tipo y paciente (índice parcial en la base
> de datos). La escritura se audita (RF18).

## `PATCH /contactos/:id` (RF14)

**Permiso:** `adm-clinica`, `recepcion`.

Actualiza `valor`, `esPrincipal` y/o `activo`.

| Código | Cuándo |
|--------|--------|
| `200` | Contacto actualizado |
| `400` | Datos inválidos |
| `404` | El contacto no es de la clínica |

## `GET /pacientes/:id/citas` (RF16)

**Permiso:** `adm-clinica`, `recepcion`, `profesional` — operación
`HistorialPaciente`.

Historial de citas del paciente con su `estado`. Un paciente de otra clínica
responde `404` (no `403`: no se revela su existencia).

```json
{
  "clinicaIdentificador": "clinica-norte",
  "pacienteId": "…",
  "citas": [ { "id": "…", "inicio": "…", "estado": "atendida", … } ]
}
```

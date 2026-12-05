# Contrato — Usuarios de la clínica (RF2)

Módulo: `api/internal/identidad` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/catalogo.http`](../http/catalogo.http)

**Permiso (matriz RF17):** solo `adm-clinica` — operación `GestionCatalogo`.

Un usuario pertenece a exactamente una clínica: la del token.
`adm_plataforma` no se crea por esta vía.

---

## `GET /usuarios`

Lista los usuarios de la clínica del token. `?clinicaId=` se ignora (I5).

| Código | Cuándo |
|--------|--------|
| `200` | Lista de usuarios |
| `401` / `403` | Token ausente o sin permiso |

```json
{
  "clinicaIdentificador": "clinica-norte",
  "usuarios": [
    { "id": "…", "idpSub": "…", "username": "recep-norte",
      "rolCodigo": "recepcion", "activo": true, "creadoEn": "…" }
  ]
}
```

## `POST /usuarios`

Crea la identidad en Keycloak (rol de realm + `clinica_id`) y la fila
`"Usuario"`. Si la base de datos falla, se compensa eliminando la identidad.

**Entrada:** `username`, `password` (≥ 8), `rol` (`adm_clinica` |
`recepcion` | `profesional`); opcionales `email`, `nombre`, `apellido`.

| Código | Cuándo |
|--------|--------|
| `201` | Usuario creado |
| `400` | Datos inválidos |
| `401` / `403` | Token ausente o sin permiso |
| `409` | El `username` ya existe en Keycloak |
| `502` | Keycloak no provisiona la identidad |

## `PATCH /usuarios/:id`

Asigna rol (`rol`) y/o baja lógica (`activo`). El cambio se aplica primero en
Keycloak y luego en la base de datos, revirtiendo el paso de Keycloak si la
base de datos falla.

- Un id de otra clínica responde `404`.
- Cambiar el rol de un profesional activo responde `409`.

| Código | Cuándo |
|--------|--------|
| `200` | Usuario actualizado |
| `400` | Datos inválidos |
| `401` / `403` | Token ausente o sin permiso |
| `404` | El usuario no pertenece a la clínica |
| `409` | Rol de profesional activo |
| `502` | Keycloak no aplicó el cambio |

> **Nota de modelo:** el dominio no guarda username ni credenciales (spec §2);
> las salidas exponen `idpSub`, no el login.

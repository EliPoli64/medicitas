# Contrato — Alta de clínica (RF1)

Módulo: `api/internal/clinicas` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/clinicas.http`](../http/clinicas.http)

---

## `POST /clinicas`

Crea una clínica y su primer administrador (`adm_clinica`).

**Permiso (matriz RF17):** solo `adm-plataforma` — operación `AltaClinica`.

### Flujo

1. Validar la entrada (`400` si algo no cumple).
2. Crear la identidad en Keycloak vía Admin API (rol de realm `adm-clinica`,
   atributo `clinica_id` = identificador). El `sub` resultante es el
   `"Usuario"."idpSub"`.
3. En **una** transacción de PostgreSQL: `INSERT "Clinica"` + `INSERT
   "Usuario"` (rol `adm_clinica`). Ambos o ninguno.
4. Si la base de datos falla, se compensa eliminando la identidad recién
   creada en Keycloak (saga con compensación; no hay XA entre servicios).

El orden IdP → BD es obligado: `"Usuario"."idpSub"` es `NOT NULL UNIQUE`, no
se puede reservar la fila antes de tener el `sub`. Una caída entre 2 y 3 deja
una identidad huérfana en Keycloak que no alcanza ningún dato (sin fila
`"Usuario"` no hay tenant: I5 se sostiene) y queda registrada en los logs.

### Entrada

```json
{
  "nombre": "Clínica Este",
  "identificador": "clinica-este",
  "zonaHoraria": "America/Costa_Rica",
  "administrador": {
    "username": "adm-este",
    "password": "secret123",
    "email": "opcional@dominio",
    "nombre": "opcional",
    "apellido": "opcional"
  }
}
```

- `identificador`: `^[a-z0-9]+(-[a-z0-9]+)*$` (mismo CHECK que la base de
  datos).
- `zonaHoraria`: zona IANA; si se omite, `America/Costa_Rica` (default del
  esquema).
- `administrador.password`: mínimo 8 caracteres.
- `administrador.username`: 3–64 caracteres (`[a-zA-Z0-9._-]`).

### Salida `201`

```json
{
  "clinica": {
    "id": "…", "identificador": "clinica-este", "nombre": "Clínica Este",
    "zonaHoraria": "America/Costa_Rica", "activo": true, "creadoEn": "…"
  },
  "administrador": {
    "usuarioId": "…", "idpSub": "…", "username": "adm-este",
    "rolCodigo": "adm_clinica"
  }
}
```

| Código | Cuándo |
|--------|--------|
| `201` | Clínica y administrador creados |
| `400` | JSON mal formado o campos inválidos (incluye `detalles`) |
| `401` | Sin token o token inválido |
| `403` | Token válido sin el rol de la matriz |
| `409` | `identificador` ya existe, o `username` ya existe en Keycloak |
| `502` | Keycloak no provisiona la identidad |
| `500` | Falla la transacción (se compensa eliminando la identidad creada) |

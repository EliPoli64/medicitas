# Contrato — Identidad y operativa (RF17)

Rutas de salud del servicio y de identidad efectiva. Sin operación de la
matriz: `/health` y `/ready` son públicas; `/me` y `/permisos` exigen un
JWT válido **y** una fila `"Usuario"` en PostgreSQL.

Módulo: `api/internal/identidad` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/identidad.http`](../http/identidad.http)

---

## `GET /health`

Sonda de vida del proceso. No toca dependencias.

| Código | Cuándo |
|--------|--------|
| `200` | El proceso responde |

```json
{ "status": "OK" }
```

## `GET /ready`

Sonda de disponibilidad: Keycloak configurado (`KC_ISSUER_URL` y
`KC_JWKS_URL`) y PostgreSQL respondiendo a `Ping`.

| Código | Cuándo |
|--------|--------|
| `200` | Todo listo |
| `503` | Falta configuración de Keycloak o PostgreSQL no responde |

```json
{ "status": "DOWN", "error": "postgres no disponible" }
```

## `GET /me`

Describe la identidad efectiva: la del JWT y la **fila de dominio**.

| Código | Cuándo |
|--------|--------|
| `200` | Identidad resuelta |
| `401` | Falta el token, la firma/JWKS falla, expiró o `azp`/`aud` no es el client `api` (`KC_CLIENT_ID`) |
| `403` | El token no tiene fila `"Usuario"`, el usuario está inactivo o el claim `clinica_id` no coincide con la base de datos |

```json
{
  "sub": "…",
  "username": "recep-norte",
  "roles": ["recepcion"],
  "clinicaIdClaim": "clinica-norte",
  "usuarioId": "…",
  "idpSub": "…",
  "activo": true,
  "clinicaIdentificador": "clinica-norte",
  "rolCodigo": "recepcion"
}
```

`clinicaIdClaim` es el claim del token (informativo). La clínica que la API
usa es `clinicaIdentificador`, que sale de la base de datos.

## `GET /permisos`

Capacidades según RF17: `operaciones` se calculan con `"Usuario"."rolCodigo"` en BD (intersección con los roles del JWT en rutas protegidas).

| Código | Cuándo |
|--------|--------|
| `200` | Capacidades calculadas |
| `401` | Falta el token, la firma/JWKS falla, expiró o `azp`/`aud` no es el client `api` (`KC_CLIENT_ID`) |

```json
{
  "roles": ["recepcion"],
  "rolCodigo": "recepcion",
  "usuarioId": "…",
  "clinicaIdentificador": "clinica-norte",
  "operaciones": ["AltaClinica", "GestionCatalogo", "…"]
}
```

La lista `operaciones` es la de `permisos.CanCodigoBD` para el `rolCodigo` de dominio; los `roles` del cuerpo reflejan el JWT.

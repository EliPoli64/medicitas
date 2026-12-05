---
name: contrato-api
description: Cómo mantener el contrato de la API: contratos en docs/api, colección .http, especificación OpenAPI (Swagger) y el índice del README.
---

# Contrato de la API

## Dónde vive cada cosa

| Artefacto | Ubicación | Quién lo consume |
|-----------|-----------|------------------|
| Contrato narrativo (permiso, códigos HTTP, notas de diseño) | `docs/etapa1/api/<dominio>.md` | Personas y agentes |
| Peticiones de ejemplo | `docs/etapa1/http/<dominio>.http` | Herramientas HTTP y personas |
| Especificación OpenAPI 3.1 | `api/openapi/openapi.yaml` | Swagger UI, generadores, validación en CI |
| Índice de contratos | `README.md` → `docs/etapa1/api/` | Personas |

## Reglas

- El README **enlaza**, no duplica: si el contrato está en `docs/etapa1/api/`, el
  README solo apunta.
- Cada endpoint nuevo se documenta en los cuatro lugares (ver skill
  `nuevo-endpoint`).
- Los códigos HTTP se documentan como tabla: `200/201/400/401/403/404/409/
  502/500` con el motivo de cada uno.
- La operación de la matriz RF17 se anota junto a cada ruta.
- `openapi.yaml` es un **artefacto generado**: se regenera y se commitea; no
  se edita a mano de forma divergente.

## Swagger

- La UI se sirve en `/swagger` solo en desarrollo (`GIN_MODE=debug` o la
  variable `SWAGGER_ENABLED=1`); en producción no se expone.
- Al cambiar un handler: se regenera la spec y se commitea el archivo.
- La validación en CI comprueba que la spec compila y que todo endpoint
  registrado en el router aparece en ella.

## Colecciones `.http`

Una colección por requisito, con casos negativos (token ausente, rol
incorrecto, clínica ajena, cuerpo inválido). Se ejecutan con el cliente HTTP
de VS Code, REST Client o `xh`/`curl`.

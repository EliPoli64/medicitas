---
name: nuevo-endpoint
description: Checklist para agregar o cambiar un endpoint de la API de MediCitas (handler, pruebas, contrato, colección HTTP y Swagger) sin romper los invariantes I1-I8.
---

# Agregar un endpoint

Un endpoint nuevo no está terminado hasta que están las cinco piezas. La
omisión de cualquiera de ellas es el error más común al revisar.

## 1. Ubicación

El handler vive en el **módulo de dominio** que le corresponde, dentro de
`api/internal/<dominio>/`:

| Dominio | Ruta | Requisitos |
|----------|------|------------|
| `identidad` | `/me`, `/permisos`, `/usuarios*` | RF2, RF17 |
| `clinicas` | `/clinicas` | RF1 |
| `catalogo` | `/servicios`, `/especialidades`, `/profesionales` | RF3, RF4 |
| `agenda` | `/profesionales/:id/horarios`, `/bloqueos` | RF5, RF6 |
| `disponibilidad` | `*/:id/disponibilidad` | RF7, RF8 |
| `citas` | `/citas*` | RF9–RF13 |
| `notas` | `/citas/:id/nota` | RF15 |
| `pacientes` | `/pacientes*`, `/contactos/:id` | RF14, RF16 |
| `operacion` | `/agenda`, `/citas/resumen` | RF20, RF21 |
| `auditoria` | `/bitacora` | RF19 |

La ruta se registra en el `Register(r *gin.Engine)` de ese módulo
(`routes.go`), no en el router global. El orden de registro en
`internal/httpapi/router.go` importa: las rutas con comodín y las estáticas
del mismo prefijo no pueden cruzarse.

## 2. Handler

- Middleware: `identidad.Secure(permisos.OpX)`. La operación debe existir en
  la matriz de `internal/permisos/permisos.go`; si es nueva, se agrega ahí
  (es el único lugar donde vive la matriz RF17).
- Tenant: `identidad.ClinicaFromContext(c, store == nil, "servicio no
  disponible")`. **Nunca** se lee `?clinicaId=` del cliente (I5).
- Duración de la cita: la fija el servicio, nunca el body (I4).
- Errores de Postgres: `postgres.IsUniqueViolation(err, "Constraint")`,
  `postgres.IsForeignKeyViolation(err)`, etc. No se escribe el SQLSTATE a mano.
- Mutaciones que cambian una agenda (horario, bloqueo, servicio,
  profesional, reserva, cancelación) deben invalidar la caché al final:
  `availabilitycache.InvalidateAgenda(ctx, clinica, profesionalID)` o
  `availabilitycache.InvalidateAgendasPorServicio(ctx, clinica, servicioID)`
  (runtime de `internal/platform/availabilitycache`, tras COMMIT).

## 3. Pruebas

- Unitaria (sin Docker): en el mismo paquete del dominio, con stores falsos.
  El router de pruebas se arma con el `Register` del módulo
  (`router_test.go` de cada paquete).
- Integración (con la pila real): `//go:build integration`, con fixtures de
  `internal/testsupport/fixtures` (clínica, profesional, servicio, horario).
- Cada invariante necesita su prueba: I1/I2 solapes, I3 horario y bloqueos,
  I4 duración, I5 aislamiento, I6 bitácora append-only, I7 liberación del
  espacio, I8 caché coherente con la BD.

```bash
cd api
go test ./...                          # unitarias
go test -tags=integration ./...        # contra la pila (docker compose up)
```

## 4. Contrato y colección HTTP

- `docs/etapa1/api/<dominio>.md`: descripción, permiso de la matriz, body de
  entrada, salida y tabla de códigos HTTP.
- `docs/etapa1/http/<dominio>.http`: colección de peticiones con casos negativos.
- `api/openapi/openapi.yaml`: la especificación (ver skill `contrato-api`).

## 5. Swagger

El endpoint debe estar en `api/openapi/openapi.yaml` (paths + schemas). Si se
genera desde el código, se regenera la spec con `swag init` y se commitea el
resultado: la spec es un artefacto, no se edita a mano en cada PR.

## Definición de terminado

Código + pruebas (unitaria e integración) + contrato en `docs/etapa1/api/` + colección
`.http` + `openapi.yaml` + README del módulo si cambió el flujo de setup.

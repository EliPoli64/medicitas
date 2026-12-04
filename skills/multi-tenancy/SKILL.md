---
name: multi-tenancy
description: Reglas de aislamiento entre clínicas (invariante I5) en MediCitas: de dónde sale el tenant, por qué se ignoran los parámetros del cliente y cómo se prueba.
---

# Multi-tenancy (I5)

## La regla

> La clínica efectiva de una petición sale **siempre** de la fila
> `"Usuario"` de PostgreSQL (vía `JWT.sub` = `"Usuario"."idpSub"`). Nunca de un
> parámetro del cliente ni del claim `clinica_id` del token.

## Por qué

El claim `clinica_id` es una **copia** que el token lleva; la fila de
`"Usuario"` es la **fuente de verdad**. Si el token y la BD discrepan, el
token está desfasado y la petición se rechaza (`identidad` lo hace con
`assertClinicaClaimAligned`: `403`). Confiar en el claim permitiría que un
token manipulado entrara a otra clínica.

## Cómo se aplica

1. `identidad.AuthRequired()` valida la firma (JWKS), `iss`, `exp` y deja la
   `Identity` en el contexto.
2. `identidad.LoadDomainUser()` resuelve el usuario en la BD, abre una
   conexión dedicada con `app.idp_sub` y publica `app.clinica_id` y
   `app.rol`, bajando el privilegio con `SET ROLE` al perfil de la matriz.
3. Los handlers piden el tenant con:
   ```go
   clinica, ok := identidad.ClinicaFromContext(c, store == nil, "servicio no disponible")
   ```
   `?clinicaId=` del cliente **se ignora** (no se lee en ningún handler).

## Segunda estrategia: RLS

Como segunda barrera, PostgreSQL aplica políticas por `app.clinica_id`:
aunque una consulta olvide el filtro, la RLS oculta las filas de otras
clínicas. `medicitas_app` es `NOBYPASSRLS`.

Detalle de políticas y medición: `docs/etapa1/rls.md` y `docs/etapa1/multi-tenancy.md`.

## Qué probar

| Prueba | Qué demuestra |
|--------|---------------|
| `TestIntegrationRLS` | La columna filtrada a mano y RLS devuelven lo mismo |
| `Test*IgnoresQuery*` (unitarias) | `?clinicaId=` no cambia el tenant |
| `TestIntegrationRF15RF18RF19NotasBitacora` | `?pacienteId=` cruzado no cruza de clínica |
| `TestListBitacoraOK` | El filtro de la bitácora no cruza de clínica |

En las unitarias: `identidad.SetUserStore(&testsupport.FakeUserStore{BySub: …})`
con usuarios de la clínica **norte**; las consultas con clínica sur deben
devolver vacío o `404`.

## Trampas

- Un store nuevo que reciba `clinicaIdent` no debe aceptar el identificador
  desde el body: se le pasa el del contexto.
- `adm_plataforma` no tiene clínica (`ClinicaIdentificador == nil`): sus
  handlers deben.rejectar con `403` cuando exigen clínica.
- La conexión con la sesión de tenant se devuelve al pool **limpiando** los
  GUC (`postgres.releaseConn`); si no se puede limpiar, se descarta la
  conexión (`driver.ErrBadConn`) para no arrastrar la clínica anterior.

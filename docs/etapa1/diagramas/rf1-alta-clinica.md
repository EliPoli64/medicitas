# RF1 — Alta de clínica con compensación (saga)

Módulo: `api/internal/clinicas` · Pruebas:
`TestIntegrationRF1AltaClinica`, `TestCreateClinicaOK`.

```mermaid
sequenceDiagram
    autonumber
    participant P as Plataforma
    participant API as API (clinicas)
    participant K as Keycloak (Admin API)
    participant DB as PostgreSQL

    P->>API: POST /clinicas {nombre, identificador, zonaHoraria, administrador}
    API->>API: validar entrada (400 si no cumple el formato)
    API->>K: CreateUser {username, password, rol adm-clinica, clinica_id}
    Note over API,K: el sub devuelto es el "Usuario"."idpSub"<br/>(NOT NULL UNIQUE: la fila no se puede<br/>reservar antes de tener el sub)
    alt Keycloak falla
        K-->>API: error (409 si el username existe)
        API-->>P: 409 / 502
    else Keycloak creó la identidad
        K-->>API: sub
        API->>DB: BEGIN
        API->>DB: INSERT "Clinica"
        API->>DB: INSERT "Usuario" (rol adm_clinica, idpSub = sub)
        alt la transacción falla
            DB-->>API: error
            API->>DB: ROLLBACK
            API->>K: DeleteUser(sub)  -- compensación
            API-->>P: 500 (la huérfana queda en logs)
        else la transacción confirma
            DB-->>API: COMMIT
            API-->>P: 201 {clinica, administrador}
        end
    end
```

## Decisiones

- **IdP → BD, no al revés.** `"Usuario"."idpSub"` es `NOT NULL UNIQUE`: sin
  el `sub` de Keycloak no existe la fila de dominio.
- **Saga con compensación, no XA.** No hay transacción distribuida entre
  Keycloak y PostgreSQL. Si la base de datos falla después del alta en
  Keycloak, la API elimina la identidad (paso inverso).
- **Huérfana tolerable.** Una caída entre el paso 2 y el 3 deja una
  identidad en Keycloak sin fila `"Usuario"`. No alcanza ningún dato: sin
  fila de dominio no hay tenant (I5 se sostiene) y queda registrada en los
  logs para limpieza.
- **Una sola transacción en la base de datos.** La clínica y su primer
  administrador se crean juntos: ambos o ninguno.

## Variante RF2 (usuarios de la clínica)

`POST /usuarios` sigue el mismo patrón: alta en Keycloak → fila
`"Usuario"` → compensación si la base de datos falla. La diferencia es que
la clínica ya existe: el tenant es el del token y el rol va en el realm.

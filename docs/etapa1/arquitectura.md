# Arquitectura Etapa 1 — MediCitas

Mapa vivo del sistema **real** (Compose multi-servicio). Prioridad: **consistencia** (Postgres), **stateless** (JWT), **latencia** (Redis RF7 sin contradecir PG: I8).

## Vista general

```mermaid
flowchart TB
  subgraph clients [Clientes]
    curl[curl_HTTP_collections]
  end

  subgraph compose [Docker_Compose_varios_servicios]
    KC[keycloak_OIDC]
    API[api_Gin_stateless]
    PG[(postgres_fuente_verdad)]
    RD[(redis_cache_RF7)]
    SEED[seed_oneshot]
  end

  curl -->|"Bearer_JWT"| API
  curl -->|"password_grant"| KC
  API -->|"JWKS_validar"| KC
  API -->|"SQL_tenant_idpSub"| PG
  API -->|"GetOrLoad_RF7"| RD
  SEED --> PG
  SEED --> KC

  subgraph identity [Identidad]
    auth[JWT_matriz_idpSub]
  end

  subgraph dominio [Dominio_hecho]
    rf1to8[RF1_8_catalogo_agenda_dispo]
    rf14to21[RF14_21_pacientes_notas_ops]
    rf9to13[RF9_13_ciclo_cita]
  end

  subgraph extra [Modulo_extra]
    rls[RLS_segunda_estrategia]
  end

  API --- identity
  API --- dominio
  API -->|"app.clinica_id"| rls
  rls --> PG
  rf9to13 -->|"INSERT_UPDATE_reprogramarCita"| PG
  rf9to13 -->|"InvalidateAgenda"| RD
  rf1to8 --> PG
  rf1to8 --> RD
```

## Módulos de la API

La API está organizada en **módulos verticales por dominio**; la
infraestructura compartida vive en `internal/platform` y los módulos **no se
importan entre sí** (lo que se necesita de otro se inyecta como función).

```text
api/
├── cmd/server/            # arranque: cablea stores, caché y Keycloak
└── internal/
    ├── httpapi/           # router: cada módulo registra sus rutas
    ├── identidad/         # JWT, permisos, usuario de dominio (RF2, RF17)
    ├── permisos/          # matriz RF17 (dato puro)
    ├── clinicas/          # RF1
    ├── catalogo/          # RF3, RF4
    ├── agenda/            # RF5, RF6
    ├── disponibilidad/    # RF7, RF8 (cálculo; wrappers finos sobre platform)
    ├── citas/             # RF9–RF13
    ├── notas/             # RF15
    ├── pacientes/         # RF14, RF16
    ├── auditoria/         # RF19 (consulta bitácora; RF18 vía platform/audit)
    ├── operacion/         # RF20, RF21
    ├── platform/          # audit, availabilitycache, availabilityversion,
    │                      # httpx, keycloak, postgres, rlsctx
    └── testsupport/       # llaves JWKS, fixtures y dobles de prueba
```

Reglas que sostienen el diseño:

- El **tenant** sale de la base de datos (I5) y se pide con
  `identidad.ClinicaFromContext`.
- La **matriz de permisos** vive aislada en `internal/permisos`; las rutas
  usan `identidad.Secure(permisos.OpX)` (intersección token ∩ rol BD, RF17).
- Los módulos **no se importan entre sí**; `httpapi/arquitectura_test.go`
  (`TestArquitectura_ModulosNoSeImportanEntreSi`) lo exige sin excepciones.
- Tras **COMMIT**, la invalidación de caché pasa por
  `internal/platform/availabilitycache` (`InvalidateAgenda`,
  `InvalidateAgendasPorServicio`).
- Los **primitivos RF18** (`Actor`, `Evento`, `Insert`, `Recorder`) viven en
  `internal/platform/audit`; `auditoria` conserva RF19.

## Ciclo de la cita

```mermaid
stateDiagram-v2
  [*] --> reservada: POST_citas
  reservada --> reprogramada: reprogramar
  reprogramada --> reservada: nueva_cita
  reservada --> cancelada: cancelar
  reservada --> atendida: desenlace
  reservada --> ausente: desenlace
  atendida --> [*]
  ausente --> [*]
  cancelada --> [*]
  reprogramada --> [*]
```

Concurrencia RF9: **READ COMMITTED** + `EXCLUDE` GiST. RF10: `app.reprogramarCita` atómica. RF13: `validarTransicionCita` + filtros `estado = reservada` en API.

## Tabla de progreso

| Bloque | Estado |
|--------|--------|
| Compose + identidad | Hecho |
| RF1–RF8 | Hecho |
| RF14–RF16, RF15, RF18–RF21 | Hecho |
| Redis / I8 en RF7 | Hecho |
| **RF9–RF13 ciclo + carrera** | **Hecho** |
| Módulo extra: RLS | Hecho |

## Defensa en una frase

Compose multi-servicio; Postgres como verdad; JWT multi-tenant con RLS encima de `clinicaId`; reserva concurrente con una ganadora; caché de disponibilidad invalidada al mutar la agenda.

## Referencia rápida (repo)

| Artefacto | Conteo |
|-----------|--------|
| Migraciones SQL (`db/migrations/`) | 7 |
| Funciones `Test*` en `api/**/*_test.go` | 321 |
| Paths OpenAPI (`api/openapi/openapi.yaml`) | 32 paths / 40 operaciones |

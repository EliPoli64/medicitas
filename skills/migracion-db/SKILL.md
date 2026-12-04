---
name: migracion-db
description: Convenciones para escribir y aplicar migraciones SQL en MediCitas (migraciones numeradas, FKs compuestas por clínica, RLS, triggers EXCLUDE y perfiles SQL de la matriz de privilegios).
---

# Migraciones de base de datos

## Dónde van

`db/migrations/NN_descripcion.sql`, numeradas y **in append-only**: una
migración aplicada no se edita. El orden importa porque la imagen `db` las
ejecuta por nombre al inicializar el volumen y el job `seed` aplica las que
falten.

Las migraciones actuales:

| Archivo | Contenido |
|---------|-----------|
| `01_schema.sql` | Tablas de negocio, restricciones, índices, triggers y `app."reprogramarCita"` |
| `02_agenda_version.sql` | Versionado autoritativo de agendas (`"AgendaVersion"`) |
| `03_rls.sql` | Row Level Security y rol de conexión `medicitas_app` |
| `04_db_roles_matrix.sql` | Perfiles SQL de menor privilegio (matrix §5.5) |
| `05_restringir_notas_clinicas.sql` | Restricción de notas clínicas |
| `06_integridad_reprogramacion.sql` | Trigger `CitaReprogramadaEnlazada`; `search_path` en triggers |
| `07_concurrencia_agenda_y_permisos_app.sql` | Advisory lock I3, horarios, `BloqueoSinSolapeProfesional`, `EXECUTE` mínimo |

## Reglas del esquema

- **Tenant por clínica**: toda tabla de negocio lleva `clinicaId` y su FK es
  **compuesta** `(clinicaId, id)`, para que una fila no pueda quedar huérfana
  de su clínica.
- **Identificadores**: `"id"` es `uuid` con `gen_random_uuid()`; los códigos
  de negocio (`"codigo"`, `"identificador"`) son texto con CHECK de formato.
- **Solapes**: las exclusiones (horarios, citas) usan `EXCLUDE USING gist`
  con `btree_gist`. La API traduce `23P01` a `409`.
- **Triggers de negocio**: `RAISE EXCEPTION` con SQLSTATE `P0001` (la API lo
  traduce a `400`).
- **Bitácora append-only**: los triggers `AuditoriaSinUpdate/SinDelete/
  SinTruncate` protegen `"Auditoria"` a nivel de motor (I6). No se agrega
  ninguna forma de `UPDATE`/`DELETE` sobre esa tabla.
- **Notas clínicas**: `05_restringir_notas_clinicas.sql` impide que una nota
  se registre si la cita no está `atendida`.

## RLS y perfiles

- La API entra como `medicitas_app` (NOBYPASSRLS) y hace `SET ROLE` al
  perfil de la matriz: `medicitas_recepcion`, `medicitas_profesional`,
  `medicitas_adm_clinica`, `medicitas_adm_plataforma`.
- El nombre del perfil SQL **sale de la tabla `"Rol"`**, nunca del request:
  ver `postgres.SQLRoleForCodigo`.
- Las políticas usan `app.clinica_id`, `app.rol` y `app.idp_sub`, que la API
  fija por conexión (`postgres.BindRLS` / `postgres.ApplyTenantGUC`).

## Al agregar una tabla

1. Crear la migración nueva (no tocar las existentes).
2. Si tiene datos de negocio: `clinicaId` + FK compuesta + política RLS en
   `03_rls.sql`-style (nueva migración) y perfil SQL si aplica.
3. Si es append-only o tiene trigger de negocio: trigger con el SQLSTATE
   esperado por la API.
4. Actualizar el **diccionario de datos** (`docs/etapa1/diccionario-datos.md`) en el
   mismo PR.
5. La migración debe correr dos veces sin error (el seed reaplica 05+ tras el initdb):
   constraints en `DO` con `IF NOT EXISTS`, triggers con `DROP ... IF EXISTS`.
6. Verificar:
   ```bash
   docker compose up --build          # aplica migraciones y semilla
   cd api && go test -tags=integration ./...
   ```

## Al tocar el seed

El job `seed/` es idempotente: si `ops."Semilla"` ya tiene la versión de
`SEED_VERSION`, sale con 0 sin duplicar. Si la migración exige datos nuevos,
se actualizan `seed/` y su README en el mismo PR.

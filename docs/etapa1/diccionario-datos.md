# Diccionario de datos — MediCitas

Descripción de cada tabla y columna del esquema. La **fuente de verdad** son
las migraciones en [`db/migrations/`](../../db/migrations); este documento las
explica y las organiza por área. Si cambia el esquema, se actualiza en el
mismo PR.

Convención del esquema: tablas y columnas en `PascalCase`/`camelCase` siempre
citadas; las tablas de negocio viven en `public` y los objetos técnicos en los
esquemas `app` (funciones de negocio) y `ops` (operación).

### Archivos de migración

| Archivo | Contenido |
|---------|-----------|
| `01_schema.sql` | Tablas, exclusiones, triggers y `app."reprogramarCita"` |
| `02_agenda_version.sql` | `"AgendaVersion"` y triggers de versión |
| `03_rls.sql` | RLS y rol de conexión `medicitas_app` |
| `04_db_roles_matrix.sql` | Perfiles SQL de menor privilegio |
| `05_restringir_notas_clinicas.sql` | Privilegios de notas clínicas |
| `06_integridad_reprogramacion.sql` | Trigger `CitaReprogramadaEnlazada`; `search_path` en triggers |
| `07_concurrencia_agenda_y_permisos_app.sql` | Advisory lock I3, `BloqueoSinSolapeProfesional`, `EXECUTE` mínimo en `app` |

## Cómo leer este documento

- **Tenant**: las tablas con `clinicaId` pertenecen a una clínica. El tenant
  de una petición sale de `"Usuario"` (invariante I5), nunca del cliente.
- **Clave compuesta**: `UNIQUE (clinicaId, id)` permite que las FKs
  compuestas impidan que una fila de una clínica apunte a otra.
- **Exclusión**: `EXCLUDE USING gist` evita solapes; la API los traduce a
  `409` (SQLSTATE `23P01`).
- **Trigger**: la regla se aplica en el motor, no solo en la aplicación.

---

## 1. Catálogos globales

### `Rol`

Roles de dominio. El código sale de aquí (nunca del request) para elegir el
perfil SQL de la matriz de privilegios.

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK |
| `codigo` | text | no | — | `UNIQUE`; valores: `adm_plataforma`, `adm_clinica`, `recepcion`, `profesional` |
| `nombre` | text | no | — | Etiqueta legible |
| `descripcion` | text | sí | — | Texto libre |
| `creadoEn` | timestamptz | no | `now()` | |
| `actualizadoEn` | timestamptz | no | `now()` | Trigger `RolActualizadoEn` |

### `TipoContacto`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK |
| `codigo` | text | no | — | `UNIQUE`; `telefono`, `email`, `direccion` |
| `nombre` | text | no | — | Etiqueta legible |

### `Especialidad`

Catálogo global de especialidades (no depende de la clínica).

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK |
| `codigo` | text | no | — | `UNIQUE` |
| `nombre` | text | no | — | |
| `activo` | boolean | no | `true` | Baja lógica |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `EspecialidadActualizadoEn` |

---

## 2. Tenant y usuarios

### `Clinica`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK |
| `identificador` | text | no | — | `UNIQUE`; CHECK `^[a-z0-9]+(?:-[a-z0-9]+)*$` |
| `nombre` | text | no | — | |
| `zonaHoraria` | text | no | `America/Costa_Rica` | Zona IANA; define el día local (RF20/RF21) |
| `activo` | boolean | no | `true` | Baja lógica |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `ClinicaActualizadoEn` |

### `Usuario`

Fila de dominio: liga el `sub` del token con el rol y la clínica (**fuente de
verdad del tenant**, I5).

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK; `UNIQUE (clinicaId, id)` |
| `idpSub` | text | no | — | `UNIQUE`; es el `sub` (JWT) del usuario en Keycloak |
| `clinicaId` | uuid | sí | — | FK `Clinica`; **nulo** solo para `adm_plataforma` (trigger `UsuarioValidarClinica`) |
| `rolId` | uuid | no | — | FK `Rol` |
| `activo` | boolean | no | `true` | Baja lógica (RF2) |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `UsuarioActualizadoEn` |

Índices: `UsuarioClinicaIdx (clinicaId)`, `UsuarioRolIdx (rolId)`.

### `Profesional`

Perfil profesional: un usuario con rol `profesional` que atiende servicios.

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK; `UNIQUE (clinicaId, id)` |
| `clinicaId` | uuid | no | — | FK `Clinica` |
| `usuarioId` | uuid | no | — | FK compuesta `(clinicaId, usuarioId)` → `Usuario`; `UNIQUE (clinicaId, usuarioId)` |
| `especialidadId` | uuid | no | — | FK `Especialidad` |
| `activo` | boolean | no | `true` | Baja lógica (RF4) |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `ProfesionalActualizadoEn` |

Triggers: `ProfesionalValidarRol` (el usuario debe tener rol `profesional`).

Índices: `ProfesionalClinicaIdx`, `ProfesionalEspecialidadIdx`.

---

## 3. Catálogo de servicios y agenda

### `Servicio`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK; `UNIQUE (clinicaId, id)` |
| `clinicaId` | uuid | no | — | FK `Clinica` |
| `nombre` | text | no | — | `UNIQUE (clinicaId, nombre)` |
| `duracionMinutos` | integer | no | — | CHECK `> 0`; **define el tamaño del espacio en la agenda (I4)** |
| `especialidadId` | uuid | no | — | FK `Especialidad` |
| `activo` | boolean | no | `true` | Baja lógica (RF3) |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `ServicioActualizadoEn` |

Índice: `ServicioClinicaIdx (clinicaId, activo)`.

### `ProfesionalServicio`

Servicios que un profesional atiende (RF4).

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `clinicaId` | uuid | no | — | Parte de la PK |
| `profesionalId` | uuid | no | — | FK compuesta → `Profesional` |
| `servicioId` | uuid | no | — | FK compuesta → `Servicio` |
| `creadoEn` | timestamptz | no | `now()` | |

PK compuesta `(clinicaId, profesionalId, servicioId)`. Trigger
`ProfesionalServicioValidarEspecialidad`: el servicio debe corresponder a la
especialidad del profesional.

### `HorarioAtencion`

Franja de atención semanal de un profesional (RF5).

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK |
| `clinicaId` | uuid | no | — | FK compuesta con `profesionalId` |
| `profesionalId` | uuid | no | — | FK compuesta → `Profesional` |
| `diaSemana` | smallint | no | — | CHECK `BETWEEN 1 AND 7` (1 = lunes … 7 = domingo) |
| `horaInicio` / `horaFin` | time | no | — | CHECK `horaInicio < horaFin`; hora **local de la clínica** |
| `vigenteDesde` | date | no | `current_date` | Inicio de vigencia |
| `vigenteHasta` | date | sí | — | CHECK `vigenteHasta >= vigenteDesde` |
| `activo` | boolean | no | `true` | Baja lógica |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `HorarioAtencionActualizadoEn` |

Exclusión `HorarioAtencionSinSolape`: no se superponen franjas del mismo
profesional, mismo día y vigencias cruzadas (solo activas).

Índice: `HorarioAtencionProfesionalIdx`.

### `Bloqueo`

Ausencia puntual del profesional (RF6).

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK |
| `clinicaId` | uuid | no | — | |
| `profesionalId` | uuid | no | — | FK compuesta → `Profesional` |
| `inicio` / `fin` | timestamptz | no | — | CHECK `inicio < fin`; instantes absolutos |
| `motivo` | text | no | — | CHECK no vacío |
| `creadoPorUsuarioId` | uuid | no | — | FK compuesta → `Usuario` |
| `creadoEn` | timestamptz | no | `now()` | |

Índice: `BloqueoProfesionalRangoIdx (clinicaId, profesionalId, inicio, fin)`.

Exclusión `BloqueoSinSolapeProfesional`: dos bloqueos del mismo profesional
no pueden solaparse (`tstzrange` semiabierto). La API traduce `23P01` a `409`.

---

## 4. Pacientes y contactos

### `Paciente`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK; `UNIQUE (clinicaId, id)` |
| `clinicaId` | uuid | no | — | FK `Clinica` |
| `identificacion` | text | no | — | `UNIQUE (clinicaId, identificacion)`; CHECK no vacío |
| `nombre` | text | no | — | CHECK no vacío |
| `fechaNacimiento` | date | no | — | |
| `activo` | boolean | no | `true` | Baja lógica |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `PacienteActualizadoEn` |

Índice: `PacienteClinicaIdx (clinicaId, activo)`.

### `ContactoPaciente`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK |
| `clinicaId` | uuid | no | — | |
| `pacienteId` | uuid | no | — | FK compuesta → `Paciente` |
| `tipoContactoId` | uuid | no | — | FK `TipoContacto` |
| `valor` | text | no | — | CHECK no vacío; **dato sensible**: se audita (RF18) |
| `esPrincipal` | boolean | no | `false` | Índice parcial `ContactoPacientePrincipalUq`: un principal por tipo y paciente |
| `activo` | boolean | no | `true` | Baja lógica |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `ContactoPacienteActualizadoEn` |

---

## 5. Citas y notas clínicas

### `Cita`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK; `UNIQUE (clinicaId, id)` |
| `clinicaId` | uuid | no | — | FK `Clinica` |
| `pacienteId` | uuid | no | — | FK compuesta → `Paciente` |
| `profesionalId` | uuid | no | — | FK compuesta → `Profesional` |
| `servicioId` | uuid | no | — | FK compuesta → `Servicio` |
| `inicio` | timestamptz | no | — | Instante de inicio (UTC) |
| `duracionMinutos` | integer | no | — | CHECK `> 0`; **lo fija el servicio (I4)**, no el cliente |
| `fin` | timestamptz | no | — | CHECK `fin > inicio`; trigger `CitaPreparar` lo calcula |
| `estado` | `EstadoCita` | no | `reservada` | Enum: `reservada`, `atendida`, `ausente`, `cancelada`, `reprogramada` |
| `canceladaEn` | timestamptz | sí | — | CHECK de coherencia de cancelación |
| `canceladaPorUsuarioId` | uuid | sí | — | FK compuesta → `Usuario` |
| `motivoCancelacion` | text | sí | — | CHECK no vacío si está cancelada |
| `citaOrigenId` | uuid | sí | — | FK compuesta → `Cita`; cita reprogramada que originó esta |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | |

CHECK `CitaCancelacionCoherente`: o el estado es `cancelada` y los tres
campos de cancelación están puestos, o no lo es y los tres están vacíos.

Exclusiones (solo citas `reservada`):

- `CitaProfesionalSinSolape` (I1): un profesional no tiene dos citas
  vigentes solapadas.
- `CitaPacienteSinSolape` (I2): un paciente no tiene dos citas vigentes
  solapadas en su clínica.

Triggers: `CitaPreparar` (calcula `fin`, aplica la duración del servicio),
`CitaValidarHorario` (I3: dentro de un horario vigente y fuera de
bloqueos), `CitaValidarTransicion` (RF13), `CitaValidarOrigen`.

Trigger `CitaReprogramadaEnlazada` (RF10, migración 06; diferido al COMMIT):
una cita solo queda `reprogramada` si existe otra con `citaOrigenId` = su `id`
en la misma clínica. Un `UPDATE` directo sin cita hija falla (`P0001`); la vía
legítima es `app."reprogramarCita"`.

Índices: `CitaProfesionalInicioIdx`, `CitaPacienteInicioIdx`,
`CitaClinicaInicioIdx`, `CitaClinicaEstadoIdx`.

### `NotaClinica`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | uuid | no | `gen_random_uuid()` | PK |
| `clinicaId` | uuid | no | — | |
| `citaId` | uuid | no | — | `UNIQUE (clinicaId, citaId)`: una nota por cita |
| `profesionalId` | uuid | no | — | FK compuesta `(clinicaId, citaId, profesionalId)` → `Cita`: **solo el profesional de la cita puede escribir** |
| `contenido` | text | no | — | CHECK no vacío; dato sensible (RF15/RF18) |
| `creadoEn` / `actualizadoEn` | timestamptz | no | `now()` | Trigger `NotaClinicaActualizadoEn` |

Trigger `NotaClinicaValidar`: la cita debe estar `atendida` y no tener nota.

Privilegios (RF15, migración 05): `medicitas_recepcion` y
`medicitas_adm_clinica` **no tienen `SELECT`** sobre esta tabla; solo el
perfil `profesional` la lee y escribe.

### `Auditoria`

Bitácora append-only de lecturas y escrituras de datos sensibles (RF18/RF19).

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | bigint | no | identidad | PK |
| `clinicaId` | uuid | sí | — | Sin FK: el rastro sobrevive a bajas |
| `usuarioId` | uuid | sí | — | Sin FK, por el mismo motivo |
| `idpSub` | text | sí | — | Identidad del actor en el IdP |
| `accion` | text | no | — | CHECK `IN ('lectura', 'escritura')` |
| `entidad` | text | no | — | CHECK no vacío; `contacto_paciente`, `nota_clinica` |
| `entidadId` | uuid | sí | — | Id del objeto tocado |
| `pacienteId` | uuid | sí | — | "sobre cuál paciente" |
| `ocurridoEn` | timestamptz | no | `now()` | |
| `requestId` | uuid | sí | — | Correlación con la petición |
| `metadata` | jsonb | no | `'{}'` | CHECK objeto; **nunca contiene valores sensibles** |

Append-only a nivel de motor: triggers `AuditoriaSinUpdate`,
`AuditoriaSinDelete`, `AuditoriaSinTruncate` (I6).

Índices: `AuditoriaClinicaFechaIdx`, `AuditoriaPacienteFechaIdx`,
`AuditoriaUsuarioFechaIdx`.

---

## 6. Versionado de agendas

### `AgendaVersion`

Versión autoritativa de la agenda de un profesional. La usa la caché para
validar cada acierto (I8).

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `clinicaId` | uuid | no | — | PK parcial; FK `Clinica` |
| `profesionalId` | uuid | no | — | PK parcial; FK compuesta → `Profesional` |
| `version` | bigint | no | `0` | Se incrementa con cada cambio de la agenda |
| `actualizadoEn` | timestamptz | no | `now()` | |

Se crea automáticamente al registrar al profesional y la mantienen los
triggers de `02_agenda_version.sql` (horarios, bloqueos, citas, servicios y
profesionales). La clave primaria ya cubre `(clinicaId, profesionalId)`; no
hay un índice secundario con las mismas columnas.

---

## 7. Esquema técnico `ops`

Objetos de operación; no forman parte del dominio y no se exponen por la API.

### `ops."LogEvento"`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | bigint | no | identidad | PK |
| `ocurridoEn` | timestamptz | no | `now()` | |
| `nivel` | text | no | — | CHECK `debug|info|warn|error|fatal` |
| `servicio` | text | no | `api` | |
| `categoria` | text | no | — | |
| `requestId` / `traceId` | uuid / text | sí | — | Correlación |
| `ruta` / `metodo` | text | sí | — | Petición HTTP |
| `status` | integer | sí | — | Código HTTP |
| `duracionMs` | integer | sí | — | CHECK `>= 0` |
| `mensaje` / `errorCodigo` / `sqlstate` | text | sí | — | |
| `metadata` | jsonb | no | `'{}'` | CHECK objeto |

### `ops."JobEjecucion"`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `id` | bigint | no | identidad | PK |
| `tipo` | text | no | — | Tipo de job (p. ej. `seed`) |
| `inicio` / `fin` | timestamptz | no / sí | `now()` | CHECK `fin >= inicio` |
| `estado` | text | no | — | CHECK `en_ejecucion|exitoso|fallido` |
| `detalle` / `error` | text | sí | — | |

### `ops."Migracion"`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `version` | text | no | — | PK; nombre del archivo de migración |
| `checksum` | text | sí | — | |
| `aplicadaEn` | timestamptz | no | `now()` | |
| `exito` | boolean | no | `true` | |
| `detalle` | text | sí | — | |

### `ops."Semilla"`

| Columna | Tipo | Nulo | Default | Reglas |
|---------|------|------|---------|--------|
| `version` | text | no | — | PK; `SEED_VERSION` |
| `aplicadoEn` | timestamptz | no | `now()` | |
| `detalle` | jsonb | no | `'{}'` | CHECK objeto |

El seed es idempotente: si esta fila ya tiene la versión actual, no vuelve a
cargar datos.

---

## 8. Esquema `app` (funciones de negocio)

Funciones (no tablas) que aplican las reglas en el motor:

| Función | Qué garantiza |
|---------|---------------|
| `app."setActualizadoEn"()` | Mantiene `actualizadoEn` |
| `app."validarUsuarioClinica"()` | Un usuario tiene clínica salvo `adm_plataforma` |
| `app."validarRolProfesional"()` | Solo un usuario con rol `profesional` puede ser `Profesional` |
| `app."validarEspecialidadProfesionalServicio"()` | El servicio corresponde a la especialidad del profesional |
| `app."prepararCita"()` | Calcula `fin` con la duración del servicio (I4) |
| `app."bloquearAgendaProfesional"(uuid, uuid)` | Lock transaccional de la agenda; serializa cita, horario y bloqueo (I3) |
| `app."validarCitaEnHorario"()` | Toma ese lock y exige horario vigente y ausencia de bloqueo (I3) |
| `app."validarCitasTrasCambioHorario"()` | Un horario más corto, inactivo o borrado no deja citas `reservada` futuras fuera de franja |
| `app."validarTransicionCita"()` | Transiciones legales de estado (RF13) |
| `app."validarCitaOrigen"()` | Una cita reprogramada apunta a su origen válida |
| `app."reprogramarCita"(...)` | Reprogramación atómica: origen `reprogramada` + nueva `reservada` enlazada |
| `app."validarReprogramacionEnlazada"()` | Una cita `reprogramada` exige su cita nueva enlazada (RF10, diferido) |
| `app."validarNotaClinica"()` | La nota exige cita atendida y profesional de la cita |
| `app."impedirMutacionAuditoria"()` | Append-only de la bitácora (I6) |

---

## 9. Resumen de invariantes y dónde se aplican

| Invariante | Dónde se aplica en el motor |
|-------------|------------------------------|
| I1 — sin solape de profesional | `CitaProfesionalSinSolape` |
| I2 — sin solape de paciente | `CitaPacienteSinSolape` |
| I3 — dentro de horario, fuera de bloqueos | `app."bloquearAgendaProfesional"` + `app."validarCitaEnHorario"` |
| I4 — la duración la fija el servicio | `app."prepararCita"` + `CHECK (duracionMinutos > 0)` |
| I5 — aislamiento entre clínicas | `clinicaId` + FKs compuestas + RLS (`03_rls.sql`) |
| I6 — bitácora append-only | `AuditoriaSinUpdate/SinDelete/SinTruncate` |
| I7 — liberación inmediata del espacio | Exclusiones + invalidación de la caché tras el COMMIT |
| I8 — la caché no contradice la BD | `"AgendaVersion"` + validación en cada acierto |

Papel de los datos: [`docs/etapa1/modelo-datos.md`](modelo-datos.md) (entidades y
3FN), [`docs/etapa1/esquema-er.md`](esquema-er.md) (diagrama ER),
[`docs/etapa1/rls.md`](rls.md) (políticas), [`docs/etapa1/disponibilidad.md`](disponibilidad.md)
(justificación de índices).

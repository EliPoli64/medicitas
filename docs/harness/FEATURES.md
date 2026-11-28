# Features

Qué existe hoy y con qué prueba se demuestra. Se actualiza cuando cambia el
comportamiento; la bitácora de abajo es el historial. Presupuesto: ~100 líneas.

## Etapa 1 (OLTP, entregada)

- API Go por módulos de dominio, PostgreSQL con RLS, Keycloak, Redis. RF1–RF21 e I1–I8
  con trazabilidad en [`docs/informe-pruebas.md`](../informe-pruebas.md).
- Contratos en `docs/api/`, OpenAPI en `api/openapi/openapi.yaml`, diccionario en
  `docs/diccionario-datos.md`, diagramas en `docs/diagramas/`.
- Regresión actual: `go test ./...` y `-tags=integration` en verde. HTTP con
  timeouts, límite de cuerpo 1 MiB y 500 sin errores internos expuestos.
  Postgres y Redis enlazados a `127.0.0.1`; contenedor de la API sin root.
  Migración 06: `reprogramada` exige cita hija; `search_path` en tres triggers.

## Harness y ecosistema de trabajo

- `AGENTS.md`: orden de lectura, convenciones, presupuesto de contexto con coordinador y
  subagentes, gate, bucle TDD y qué actualizar después de cada tarea.
- Subagentes fijados en `.cursor/agents/`: `medicitas-step` (mecánico) y `medicitas-hard`
  (difícil). Regla de Cursor en `.cursor/rules/medicitas.mdc`.
- Skills en `skills/` (proyecto): `ponytail` (siempre), `test-driven-development`,
  `commit-work`, `golang-testing`, `golang-code-style`, `bash-defensive-patterns`, y las
  seis de dominio. En Linux los enlaces vienen del clon; en Windows,
  `scripts/link-skills.ps1`.
- `scripts/gate.sh`: vet, unitarias, integración si la pila está arriba,
  pruebas de Etapa 2. `e2e-smoke.sh` portable (Linux, macOS, Git Bash);
  `--with-go` sin `--network host`. Prueba de arquitectura de imports en
  `httpapi/arquitectura_test.go`.

## Etapa 2 (OLAP): lo hecho

- **Conjunto de control** `etapa2/control/`: 3 clínicas, 4 profesionales, 2 periodos, 5 estados,
  2 reprogramaciones, un duplicado, una versión atrasada, 4 inválidos y un cambio de
  especialidad. Esperados calculados a mano (E2-5, E2-8, E2-9, SCD2).
- **Pruebas del control** `etapa2/tests/` (20): coberturas de la spec, contadores de lote,
  un hecho por cita, versión atrasada, reprogramación, las cuatro fórmulas con denominador nulo
  y SCD2. Verificadas por mutación.
- **OLTP como fuente** (4 pruebas de integración, E2-1/E2-2/E2-8): `actualizadoEn` avanza en cada
  cambio; reprogramar crea una cita enlazada en una transacción; una confirmación tardía queda
  por debajo del máximo (el corte debe pausar escrituras); ningún perfil de la app borra citas.

## Bitácora

Una línea por feature terminada, la más nueva al final. Se llena en el mismo commit.

| Fecha | Feature | Requisitos | Pruebas | Commit |
|-------|---------|------------|---------|--------|
| 2026-11-28 | Gate, harness y subagentes | R9 | `./scripts/gate.sh` | sin commit |
| 2026-11-28 | Skills en el proyecto (Linux y Windows) | R9 | `link-skills.ps1` en Windows | sin commit |
| 2026-11-28 | Control de Etapa 2 y oráculo | E2-5, E2-8, E2-9, SCD2 | `etapa2/tests` (20) | sin commit |
| 2026-11-28 | Garantías del OLTP como fuente | E2-1, E2-2, E2-8 | `TestE2_*` (4) | sin commit |
| 2026-11-28 | Fixtures únicos (`fixtures.Sufijo`) | I1 | integración paralela estable | sin commit |
| 2026-11-28 | Timeouts HTTP, límite 1 MiB, 500 seguros | R9 | unitarias handlers | sin commit |
| 2026-11-28 | Migración 06 reprogramación + triggers | I1, RF10 | `TestRF10_ReprogramadaSinCitaHijaSeRechaza` | sin commit |
| 2026-11-28 | Smoke portable y `--with-go` sin host net | R9 | `e2e-smoke.sh` | sin commit |
| 2026-11-28 | Bind 127.0.0.1 y API non-root | R9 | compose + integración | sin commit |
| 2026-11-28 | Prueba arquitectura imports dominio | conv. 7 | `arquitectura_test.go` | sin commit |

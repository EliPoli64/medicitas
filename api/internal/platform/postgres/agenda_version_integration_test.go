//go:build integration

package postgres

// Pruebas de integración del versionado autoritativo de agendas en PostgreSQL.
// Requieren un PostgreSQL real con las migraciones 01_schema.sql y
// 02_agenda_version.sql aplicadas.
//
// Variables de entorno (con defaults para el contenedor aislado):
//   DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME.

import (
	"context"
	"database/sql"
	"fmt"
	"sync"
	"testing"
	"time"

	"medicitas/api/internal/testsupport/env"
	"medicitas/api/internal/testsupport/fixtures"

)

// agendaVersionDB abre una conexión directa a PostgreSQL.
// versionDeAgenda lee la versión autoritativa de una agenda.
// fixturesAgendaVersion crea una clínica mínima con profesional, servicio y
// asociación. Devuelve los IDs generados.
func fixturesAgendaVersion(t testing.TB, db *sql.DB) (clinicaID, profesionalID, servicioID, usuarioID string) {
	t.Helper()
	sufNum := time.Now().UnixNano()
	ident := fmt.Sprintf("clinica-%d", sufNum)

	clinicaID = fixtures.NewUUID()
	usuarioID = fixtures.NewUUID()
	especialidadID := fixtures.NewUUID()
	profesionalID = fixtures.NewUUID()
	servicioID = fixtures.NewUUID()

	ctx := context.Background()

	// Asegura el rol de profesional; varios tests comparten el mismo rol.
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Rol" ("id", "codigo", "nombre") VALUES (gen_random_uuid(), 'profesional', 'Profesional') ON CONFLICT ("codigo") DO NOTHING`)
	var rolID string
	if err := db.QueryRow(`SELECT "id"::text FROM "Rol" WHERE "codigo" = 'profesional'`).Scan(&rolID); err != nil {
		t.Fatalf("obtener rol profesional: %v", err)
	}

	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Clinica" ("id", "identificador", "nombre") VALUES ($1::uuid, $2, $3)`,
		clinicaID, ident, "Clínica "+ident)
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Usuario" ("id", "idpSub", "clinicaId", "rolId", "activo") VALUES ($1::uuid, $2, $3::uuid, $4::uuid, true)`,
		usuarioID, fmt.Sprintf("idp-%d", sufNum), clinicaID, rolID)
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Especialidad" ("id", "codigo", "nombre") VALUES ($1::uuid, $2, $3)`,
		especialidadID, fmt.Sprintf("esp-%d", sufNum), fmt.Sprintf("Especialidad %d", sufNum))
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Profesional" ("id", "clinicaId", "usuarioId", "especialidadId", "activo") VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, true)`,
		profesionalID, clinicaID, usuarioID, especialidadID)
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Servicio" ("id", "clinicaId", "nombre", "duracionMinutos", "especialidadId", "activo") VALUES ($1::uuid, $2::uuid, $3, 30, $4::uuid, true)`,
		servicioID, clinicaID, fmt.Sprintf("Servicio %d", sufNum), especialidadID)
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "ProfesionalServicio" ("clinicaId", "profesionalId", "servicioId") VALUES ($1::uuid, $2::uuid, $3::uuid)`,
		clinicaID, profesionalID, servicioID)

	return clinicaID, profesionalID, servicioID, usuarioID
}

// proximoLunesLocal devuelve el próximo lunes (no hoy) a las 00:00 local de
// Costa Rica, junto con su ISO day-of-week (1 = lunes).
// fixtureHorarioYPaciente crea un horario de atención de 09:00 a 12:00 en el
// próximo lunes y un paciente, para poder insertar citas válidas.
// insertarCitaReservada inserta una cita válida en el horario creado por
// fixtureHorarioYPaciente. El offsetEnMinutos permite desplazar el inicio
// dentro de la franja 09:00-12:00 para evitar solapes.
// crearSegundoProfesional crea un profesional adicional en la misma clínica,
// habilitado para el mismo servicio y con horario de atención en la misma
// franja que el profesional original. Devuelve el id del profesional y su usuario.
func TestAgendaVersionCreadaAlRegistrarProfesional(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	ctx := context.Background()
	sufNum := time.Now().UnixNano()
	ident := fmt.Sprintf("clinica-%d", sufNum)
	clinicaID := fixtures.NewUUID()
	usuarioID := fixtures.NewUUID()
	especialidadID := fixtures.NewUUID()
	profesionalID := fixtures.NewUUID()

	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Rol" ("id", "codigo", "nombre") VALUES (gen_random_uuid(), 'profesional', 'Profesional') ON CONFLICT ("codigo") DO NOTHING`)
	var rolID string
	if err := db.QueryRow(`SELECT "id"::text FROM "Rol" WHERE "codigo" = 'profesional'`).Scan(&rolID); err != nil {
		t.Fatalf("obtener rol profesional: %v", err)
	}
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Clinica" ("id", "identificador", "nombre") VALUES ($1::uuid, $2, $3)`,
		clinicaID, ident, "Clínica "+ident)
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Usuario" ("id", "idpSub", "clinicaId", "rolId", "activo") VALUES ($1::uuid, $2, $3::uuid, $4::uuid, true)`,
		usuarioID, fmt.Sprintf("idp-%d", sufNum), clinicaID, rolID)
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Especialidad" ("id", "codigo", "nombre") VALUES ($1::uuid, $2, $3)`,
		especialidadID, fmt.Sprintf("esp-%d", sufNum), fmt.Sprintf("Especialidad %d", sufNum))
	fixtures.MustExec(ctx, t, db,
		`INSERT INTO "Profesional" ("id", "clinicaId", "usuarioId", "especialidadId", "activo") VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, true)`,
		profesionalID, clinicaID, usuarioID, especialidadID)

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != 0 {
		t.Fatalf("versión inicial = %d, want 0", v)
	}
}

func TestAgendaVersionRF5InsertarHorarioIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, _, usuarioID := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	fixtures.MustExec(context.Background(), t, db,
		`INSERT INTO "HorarioAtencion" ("clinicaId", "profesionalId", "diaSemana", "horaInicio", "horaFin", "vigenteDesde", "activo")
		 VALUES ($1::uuid, $2::uuid, 1, '08:00:00', '12:00:00', current_date, true)`,
		clinicaID, profesionalID)

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("tras INSERT horario: versión = %d, want %d", v, v0+1)
	}

	// UPDATE sin cambios relevantes (solo actualizadoEn) no debe incrementar.
	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "HorarioAtencion" SET "actualizadoEn" = now() WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid`,
		clinicaID, profesionalID)
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("UPDATE irrelevante cambió la versión a %d", v)
	}

	// UPDATE con cambio relevante debe incrementar.
	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "HorarioAtencion" SET "horaFin" = '13:00:00' WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid`,
		clinicaID, profesionalID)
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+2 {
		t.Fatalf("tras UPDATE horario: versión = %d, want %d", v, v0+2)
	}

	_ = usuarioID
}

func TestAgendaVersionRF6BloqueoInsertDelete(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, _, usuarioID := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	var bloqueoID string
	err := db.QueryRow(
		`INSERT INTO "Bloqueo" ("clinicaId", "profesionalId", "inicio", "fin", "motivo", "creadoPorUsuarioId")
		 VALUES ($1::uuid, $2::uuid, now(), now() + interval '1 hour', 'motivo', $3::uuid)
		 RETURNING "id"::text`,
		clinicaID, profesionalID, usuarioID,
	).Scan(&bloqueoID)
	if err != nil {
		t.Fatalf("insertar bloqueo: %v", err)
	}
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("tras INSERT bloqueo: versión = %d, want %d", v, v0+1)
	}

	fixtures.MustExec(context.Background(), t, db,
		`DELETE FROM "Bloqueo" WHERE "id" = $1::uuid`,
		bloqueoID)
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+2 {
		t.Fatalf("tras DELETE bloqueo: versión = %d, want %d", v, v0+2)
	}
}

func TestAgendaVersionRF3ServicioDuracionAfectaMultiplesProfesionales(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, p1, servicioID, _ := fixtures.AgendaVersion(t, db)

	// Segundo profesional con el mismo servicio.
	p2Usuario := fixtures.NewUUID()
	p2 := fixtures.NewUUID()
	fixtures.MustExec(context.Background(), t, db,
		`INSERT INTO "Usuario" ("id", "idpSub", "clinicaId", "rolId", "activo")
		 SELECT $1::uuid, $1::text, $2::uuid, "id", true FROM "Rol" WHERE "codigo" = 'profesional'`,
		p2Usuario, clinicaID)
	fixtures.MustExec(context.Background(), t, db,
		`INSERT INTO "Profesional" ("id", "clinicaId", "usuarioId", "especialidadId", "activo")
		 SELECT $1::uuid, $2::uuid, $3::uuid, "especialidadId", true FROM "Profesional" WHERE "id" = $4::uuid`,
		p2, clinicaID, p2Usuario, p1)
	fixtures.MustExec(context.Background(), t, db,
		`INSERT INTO "ProfesionalServicio" ("clinicaId", "profesionalId", "servicioId") VALUES ($1::uuid, $2::uuid, $3::uuid)`,
		clinicaID, p2, servicioID)

	v0p1 := fixtures.VersionDeAgenda(t, db, clinicaID, p1)
	v0p2 := fixtures.VersionDeAgenda(t, db, clinicaID, p2)

	// Cambio de duración: ambos profesionales deben verse afectados.
	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "Servicio" SET "duracionMinutos" = 45 WHERE "id" = $1::uuid`,
		servicioID)

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, p1); v != v0p1+1 {
		t.Fatalf("p1 tras cambio duración: versión = %d, want %d", v, v0p1+1)
	}
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, p2); v != v0p2+1 {
		t.Fatalf("p2 tras cambio duración: versión = %d, want %d", v, v0p2+1)
	}
}

func TestAgendaVersionRF3NombreServicioNoIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, _ := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "Servicio" SET "nombre" = 'Otro nombre' WHERE "id" = $1::uuid`,
		servicioID)

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0 {
		t.Fatalf("cambio de nombre incrementó la versión a %d", v)
	}
}

func TestAgendaVersionOperacionRechazadaNoIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, _, _ := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	// Horario con horaInicio >= horaFin debe fallar por CHECK.
	_, err := db.Exec(
		`INSERT INTO "HorarioAtencion" ("clinicaId", "profesionalId", "diaSemana", "horaInicio", "horaFin", "vigenteDesde", "activo")
		 VALUES ($1::uuid, $2::uuid, 1, '18:00:00', '08:00:00', current_date, true)`,
		clinicaID, profesionalID)
	if err == nil {
		t.Fatal("se esperaba error de CHECK")
	}

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0 {
		t.Fatalf("operación rechazada incrementó la versión a %d", v)
	}
}

func TestAgendaVersionRollbackRevierteIncremento(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, _, _ := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	tx, err := db.BeginTx(context.Background(), nil)
	if err != nil {
		t.Fatalf("begin: %v", err)
	}

	fixtures.MustExec(context.Background(), t, tx,
		`INSERT INTO "HorarioAtencion" ("clinicaId", "profesionalId", "diaSemana", "horaInicio", "horaFin", "vigenteDesde", "activo")
		 VALUES ($1::uuid, $2::uuid, 1, '08:00:00', '12:00:00', current_date, true)`,
		clinicaID, profesionalID)

	// Dentro de la transacción la versión ya debe reflejar el cambio.
	var vTx int64
	if err := tx.QueryRow(
		`SELECT "version" FROM "AgendaVersion" WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid`,
		clinicaID, profesionalID).Scan(&vTx); err != nil {
		t.Fatalf("leer versión en tx: %v", err)
	}
	if vTx != v0+1 {
		t.Fatalf("versión dentro de tx = %d, want %d", vTx, v0+1)
	}

	if err := tx.Rollback(); err != nil {
		t.Fatalf("rollback: %v", err)
	}

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0 {
		t.Fatalf("tras rollback: versión = %d, want %d", v, v0)
	}
}

func TestAgendaVersionRF4CambioEstadoProfesional(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, _, _ := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "Profesional" SET "activo" = false WHERE "id" = $1::uuid`,
		profesionalID)
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("tras desactivar profesional: versión = %d, want %d", v, v0+1)
	}
}

func TestAgendaVersionRF4CambioServiciosHabilitados(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, _ := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	fixtures.MustExec(context.Background(), t, db,
		`DELETE FROM "ProfesionalServicio" WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid AND "servicioId" = $3::uuid`,
		clinicaID, profesionalID, servicioID)
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("tras quitar servicio: versión = %d, want %d", v, v0+1)
	}
}

func TestAgendaVersionAislamientoPorClinica(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaA, pA, _, _ := fixtures.AgendaVersion(t, db)
	clinicaB, pB, _, _ := fixtures.AgendaVersion(t, db)

	v0A := fixtures.VersionDeAgenda(t, db, clinicaA, pA)
	v0B := fixtures.VersionDeAgenda(t, db, clinicaB, pB)

	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "Profesional" SET "activo" = false WHERE "id" = $1::uuid`,
		pA)

	if v := fixtures.VersionDeAgenda(t, db, clinicaA, pA); v != v0A+1 {
		t.Fatalf("clínica A: versión = %d, want %d", v, v0A+1)
	}
	if v := fixtures.VersionDeAgenda(t, db, clinicaB, pB); v != v0B {
		t.Fatalf("clínica B se vio afectada: versión = %d, want %d", v, v0B)
	}
}

func TestAgendaVersionConcurrenciaNoPierdeIncrementos(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, _, _ := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	const n = 10
	var wg sync.WaitGroup
	wg.Add(n)
	errs := make(chan error, n)

	for i := 0; i < n; i++ {
		go func(i int) {
			defer wg.Done()
			hi := fmt.Sprintf("%02d:00:00", 8+i)
			hf := fmt.Sprintf("%02d:30:00", 8+i)
			_, err := db.Exec(
				`INSERT INTO "HorarioAtencion" ("clinicaId", "profesionalId", "diaSemana", "horaInicio", "horaFin", "vigenteDesde", "activo")
				 VALUES ($1::uuid, $2::uuid, 1, $3::time, $4::time, current_date, true)`,
				clinicaID, profesionalID, hi, hf)
			if err != nil {
				errs <- err
			}
		}(i)
	}
	wg.Wait()
	close(errs)

	for err := range errs {
		t.Fatalf("insert concurrente falló: %v", err)
	}

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+n {
		t.Fatalf("versión final = %d, want %d", v, v0+n)
	}
}

func TestAgendaVersionCitaInsertIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	fixtures.CitaReservada(t, db, clinicaID, profesionalID, servicioID, pacienteID, citaBase, 0)

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("tras INSERT cita reservada: versión = %d, want %d", v, v0+1)
	}
	_ = usuarioID
}

func TestAgendaVersionCitaCancelacionIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	citaID := fixtures.CitaReservada(t, db, clinicaID, profesionalID, servicioID, pacienteID, citaBase, 0)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "Cita" SET "estado" = 'cancelada', "canceladaEn" = now(), "canceladaPorUsuarioId" = $1::uuid, "motivoCancelacion" = 'paciente canceló' WHERE "id" = $2::uuid`,
		usuarioID, citaID)

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("tras cancelar cita: versión = %d, want %d", v, v0+1)
	}
}

func TestAgendaVersionCitaAtendidaIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	// Cita del lunes pasado para que el desenlace sea permitido por validarTransicionCita.
	citaID := fixtures.CitaReservada(t, db, clinicaID, profesionalID, servicioID, pacienteID, citaBase.AddDate(0, 0, -7), 0)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "Cita" SET "estado" = 'atendida' WHERE "id" = $1::uuid`,
		citaID)

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("tras atender cita: versión = %d, want %d", v, v0+1)
	}
	_ = usuarioID
}

func TestAgendaVersionCitaReprogramacionIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	citaID := fixtures.CitaReservada(t, db, clinicaID, profesionalID, servicioID, pacienteID, citaBase, 0)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	// Reprogramar 30 minutos después, mismo profesional.
	nuevoInicio := citaBase.Add(30 * time.Minute).UTC()
	fixtures.MustExec(context.Background(), t, db,
		`SELECT app."reprogramarCita"($1::uuid, $2::uuid, $3::timestamptz)`,
		citaID, clinicaID, nuevoInicio)

	// UPDATE a 'reprogramada' + INSERT de la nueva cita reservada.
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+2 {
		t.Fatalf("tras reprogramar cita: versión = %d, want %d", v, v0+2)
	}
	_ = usuarioID
}

func TestAgendaVersionCitaReprogramacionEntreProfesionales(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalA, servicioID, _ := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalA)
	profesionalB, _ := fixtures.SegundoProfesional(t, db, clinicaID, servicioID, citaBase)

	citaID := fixtures.CitaReservada(t, db, clinicaID, profesionalA, servicioID, pacienteID, citaBase, 0)
	vA0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalA)
	vB0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalB)

	// Reprogramar al mismo horario pero con el profesional B.
	fixtures.MustExec(context.Background(), t, db,
		`SELECT app."reprogramarCita"($1::uuid, $2::uuid, $3::timestamptz, $4::uuid)`,
		citaID, clinicaID, citaBase.UTC(), profesionalB)

	// El profesional A deja de tener la cita reservada (UPDATE a reprogramada).
	if vA := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalA); vA != vA0+1 {
		t.Fatalf("versión profesional A = %d, want %d", vA, vA0+1)
	}
	// El profesional B recibe la nueva cita reservada (INSERT).
	if vB := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalB); vB != vB0+1 {
		t.Fatalf("versión profesional B = %d, want %d", vB, vB0+1)
	}
}

func TestAgendaVersionCitaRollbackNoIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	tx, err := db.BeginTx(context.Background(), nil)
	if err != nil {
		t.Fatalf("begin: %v", err)
	}

	inicio := citaBase.UTC()
	fixtures.MustExec(context.Background(), t, tx,
		`INSERT INTO "Cita" ("id", "clinicaId", "pacienteId", "profesionalId", "servicioId", "inicio", "duracionMinutos", "fin", "estado")
		 VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::uuid, $6::timestamptz, 30, $6::timestamptz + interval '30 minutes', 'reservada')`,
		fixtures.NewUUID(), clinicaID, pacienteID, profesionalID, servicioID, inicio)

	if err := tx.Rollback(); err != nil {
		t.Fatalf("rollback: %v", err)
	}

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0 {
		t.Fatalf("tras rollback: versión = %d, want %d", v, v0)
	}
	_ = usuarioID
}

func TestAgendaVersionCitaOperacionRechazadaNoIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, usuarioID := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	// Insertar una cita que se solapa con ella misma: la segunda debe fallar
	// por el EXCLUDE de Cita.
	fixtures.CitaReservada(t, db, clinicaID, profesionalID, servicioID, pacienteID, citaBase, 0)
	_, err := db.Exec(
		`INSERT INTO "Cita" ("id", "clinicaId", "pacienteId", "profesionalId", "servicioId", "inicio", "duracionMinutos", "fin", "estado")
		 VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::uuid, $6::timestamptz, 30, $6::timestamptz + interval '30 minutes', 'reservada')`,
		fixtures.NewUUID(), clinicaID, pacienteID, profesionalID, servicioID, citaBase.UTC())
	if err == nil {
		t.Fatal("se esperaba error de solapamiento")
	}

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+1 {
		t.Fatalf("operación rechazada cambió la versión a %d", v)
	}
	_ = usuarioID
}

func TestAgendaVersionCitaConcurrenciaNoPierdeIncrementos(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, servicioID, _ := fixtures.AgendaVersion(t, db)
	citaBase, pacienteID := fixtures.HorarioYPaciente(t, db, clinicaID, profesionalID)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	const n = 5
	var wg sync.WaitGroup
	wg.Add(n)
	errs := make(chan error, n)

	for i := 0; i < n; i++ {
		go func(i int) {
			defer wg.Done()
			_, err := db.Exec(
				`INSERT INTO "Cita" ("id", "clinicaId", "pacienteId", "profesionalId", "servicioId", "inicio", "duracionMinutos", "fin", "estado")
				 VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::uuid, $6::timestamptz, 30, $6::timestamptz + interval '30 minutes', 'reservada')`,
				fixtures.NewUUID(), clinicaID, pacienteID, profesionalID, servicioID, citaBase.Add(time.Duration(i*30)*time.Minute).UTC())
			if err != nil {
				errs <- err
			}
		}(i)
	}
	wg.Wait()
	close(errs)

	for err := range errs {
		t.Fatalf("insert concurrente de cita falló: %v", err)
	}

	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+n {
		t.Fatalf("versión final = %d, want %d", v, v0+n)
	}
}

func TestAgendaVersionBloqueoUpdateIncrementa(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, _, usuarioID := fixtures.AgendaVersion(t, db)
	v0 := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID)

	var bloqueoID string
	if err := db.QueryRow(
		`INSERT INTO "Bloqueo" ("clinicaId", "profesionalId", "inicio", "fin", "motivo", "creadoPorUsuarioId")
		 VALUES ($1::uuid, $2::uuid, now(), now() + interval '1 hour', 'motivo', $3::uuid)
		 RETURNING "id"::text`,
		clinicaID, profesionalID, usuarioID,
	).Scan(&bloqueoID); err != nil {
		t.Fatalf("insertar bloqueo: %v", err)
	}
	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "Bloqueo" SET "motivo" = 'motivo editado' WHERE "id" = $1::uuid`,
		bloqueoID)
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != v0+2 {
		t.Fatalf("tras UPDATE bloqueo: versión = %d, want %d", v, v0+2)
	}
}

func TestAgendaVersionHorarioMoverProfesionalIncrementaAmbos(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, p1, _, _ := fixtures.AgendaVersion(t, db)
	p2Usuario := fixtures.NewUUID()
	p2 := fixtures.NewUUID()
	fixtures.MustExec(context.Background(), t, db,
		`INSERT INTO "Usuario" ("id", "idpSub", "clinicaId", "rolId", "activo")
		 SELECT $1::uuid, $1::text, $2::uuid, "id", true FROM "Rol" WHERE "codigo" = 'profesional'`,
		p2Usuario, clinicaID)
	fixtures.MustExec(context.Background(), t, db,
		`INSERT INTO "Profesional" ("id", "clinicaId", "usuarioId", "especialidadId", "activo")
		 SELECT $1::uuid, $2::uuid, $3::uuid, "especialidadId", true FROM "Profesional" WHERE "id" = $4::uuid`,
		p2, clinicaID, p2Usuario, p1)

	fixtures.MustExec(context.Background(), t, db,
		`INSERT INTO "HorarioAtencion" ("clinicaId", "profesionalId", "diaSemana", "horaInicio", "horaFin", "vigenteDesde", "activo")
		 VALUES ($1::uuid, $2::uuid, 1, '08:00:00', '12:00:00', current_date, true)`,
		clinicaID, p1)
	v1 := fixtures.VersionDeAgenda(t, db, clinicaID, p1)
	v2 := fixtures.VersionDeAgenda(t, db, clinicaID, p2)

	fixtures.MustExec(context.Background(), t, db,
		`UPDATE "HorarioAtencion" SET "profesionalId" = $3::uuid
		 WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid`,
		clinicaID, p1, p2)
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, p2); v != v2+1 {
		t.Fatalf("agenda destino = %d, want %d", v, v2+1)
	}
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, p1); v != v1+1 {
		t.Fatalf("agenda origen = %d, want %d", v, v1+1)
	}
}

func TestAgendaVersionIncrementoCreaFilaSiFalta(t *testing.T) {
	db := env.OpenPostgres(t)
	defer db.Close()

	clinicaID, profesionalID, _, _ := fixtures.AgendaVersion(t, db)
	fixtures.MustExec(context.Background(), t, db,
		`DELETE FROM "AgendaVersion" WHERE "clinicaId" = $1::uuid AND "profesionalId" = $2::uuid`,
		clinicaID, profesionalID)
	fixtures.MustExec(context.Background(), t, db,
		`INSERT INTO "HorarioAtencion" ("clinicaId", "profesionalId", "diaSemana", "horaInicio", "horaFin", "vigenteDesde", "activo")
		 VALUES ($1::uuid, $2::uuid, 2, '08:00:00', '12:00:00', current_date, true)`,
		clinicaID, profesionalID)
	if v := fixtures.VersionDeAgenda(t, db, clinicaID, profesionalID); v != 1 {
		t.Fatalf("versión recreada = %d, want 1", v)
	}
}

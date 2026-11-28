//go:build integration

package agenda

// Pruebas de integración de la invalidación contra Redis real.
//
// Usan la API (handlers RF5/RF6) con stores falsos y una Cache respaldada por
// Redis. No requieren PostgreSQL: el objetivo es comprobar que el handler
// publica un epoch nuevo y que la entrada cacheada del epoch anterior deja de
// servirse.
//
// Variables de entorno, iguales al resto de las pruebas de Redis:
//
//	REDIS_ADDR      host:puerto (por defecto localhost:6379)
//	REDIS_PASSWORD  password opcional
//	REDIS_DB        base lógica (por defecto 15)
//
// Cada prueba usa un prefijo único y limpia solo sus claves con SCAN+DEL; no
// se usa FLUSHDB.

import (
	"net/http"
	"testing"
	"medicitas/api/internal/testsupport"

	"medicitas/api/internal/permisos"
	"medicitas/api/internal/platform/availabilitycache"
	rediscache "medicitas/api/internal/testsupport/rediscache"
)

func TestIntegrationRF5InvalidaCache(t *testing.T) {
	cache, client, prefix := rediscache.New(t)
	req := availabilitycache.Request{
		ClinicaID:     "clinica-norte",
		ProfesionalID: "p1",
		ServicioID:    "s1",
		Fecha:         "2026-11-20",
		PasoMinutos:   30,
	}
	before := rediscache.Seed(t, cache, client, prefix, req)

	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	t.Cleanup(srv.Close)

	sched := &fakeScheduleStore{
		owners:       map[string]string{"p1": "u-prof"},
		byProf:       map[string][]Schedule{},
		horarioOwner: map[string]string{},
	}
	r := setupAgendaTestEnv(t, srv.URL, sched, &fakeBlockStore{}, admAgendaUser())

	body := `{"diaSemana":1,"horaInicio":"09:00","horaFin":"12:00","vigenteDesde":"2026-01-01"}`
	code, w := testsupport.DoJSON(t, r, http.MethodPost, "/profesionales/p1/horarios",
		mintAgenda(t, tk, []string{permisos.RoleAdmClinica}), body)
	if code != http.StatusCreated {
		t.Fatalf("status=%d body=%s", code, w.Body.String())
	}

	rediscache.AssertInvalidated(t, cache, client, prefix, req, before)
}

func TestIntegrationRF6InvalidaCache(t *testing.T) {
	cache, client, prefix := rediscache.New(t)
	req := availabilitycache.Request{
		ClinicaID:     "clinica-norte",
		ProfesionalID: "p1",
		ServicioID:    "s1",
		Fecha:         "2026-11-20",
		PasoMinutos:   30,
	}
	before := rediscache.Seed(t, cache, client, prefix, req)

	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	t.Cleanup(srv.Close)

	sched := &fakeScheduleStore{
		owners:       map[string]string{"p1": "u-prof"},
		byProf:       map[string][]Schedule{},
		horarioOwner: map[string]string{},
	}
	blocks := &fakeBlockStore{
		byProf:       map[string][]Block{"p1": {{ID: "b1", ProfesionalID: "p1", Motivo: "x"}}},
		bloqueoOwner: map[string]string{"b1": "p1"},
	}
	r := setupAgendaTestEnv(t, srv.URL, sched, blocks, admAgendaUser())

	code, _ := testsupport.DoJSON(t, r, http.MethodDelete, "/bloqueos/b1",
		mintAgenda(t, tk, []string{permisos.RoleAdmClinica}), "")
	if code != http.StatusNoContent {
		t.Fatalf("status=%d want 204", code)
	}

	rediscache.AssertInvalidated(t, cache, client, prefix, req, before)
}

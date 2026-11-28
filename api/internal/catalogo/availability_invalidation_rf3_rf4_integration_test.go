//go:build integration

package catalogo

// Prueba de integración de la invalidación de RF3 (cambio de duración de un
// servicio) contra Redis real. Verifica que, cuando un servicio está habilitado
// para varios profesionales, el epoch de cada uno de ellos rota y las entradas
// cacheadas anteriores dejan de servirse.

import (
	"net/http"
	"testing"
	"medicitas/api/internal/testsupport"

	"medicitas/api/internal/platform/availabilitycache"
	rediscache "medicitas/api/internal/testsupport/rediscache"
)

func TestIntegrationRF3DuracionInvalidaMultiplesProfesionales(t *testing.T) {
	cache, client, prefix := rediscache.New(t)

	reqP1 := availabilitycache.Request{
		ClinicaID:     "clinica-norte",
		ProfesionalID: "p1",
		ServicioID:    "s1",
		Fecha:         "2026-11-20",
		PasoMinutos:   30,
	}
	reqP2 := availabilitycache.Request{
		ClinicaID:     "clinica-norte",
		ProfesionalID: "p2",
		ServicioID:    "s1",
		Fecha:         "2026-11-20",
		PasoMinutos:   30,
	}

	beforeP1 := rediscache.Seed(t, cache, client, prefix, reqP1)
	beforeP2 := rediscache.Seed(t, cache, client, prefix, reqP2)

	tk := testsupport.NewKeys(t)
	srv := tk.JWKSServer(t)
	t.Cleanup(srv.Close)

	svcs := &fakeServiceStore{
		updated: Service{ID: "s1", Nombre: "Consulta", DuracionMinutos: 45, Activo: true},
		profesionalesPorServicio: map[string][]string{
			"s1": {"p1", "p2"},
		},
	}
	r := setupCatalogoTestEnv(t, srv.URL, nil, svcs, nil, &testsupport.FakeIdentityAdmin{}, admClinicaUser())

	code, w := testsupport.DoJSON(t, r, http.MethodPatch, "/servicios/s1", mintAdm(t, tk), `{"duracionMinutos":45}`)
	if code != http.StatusOK {
		t.Fatalf("status=%d body=%s", code, w.Body.String())
	}

	rediscache.AssertInvalidated(t, cache, client, prefix, reqP1, beforeP1)
	rediscache.AssertInvalidated(t, cache, client, prefix, reqP2, beforeP2)
}

// Comando server: arranque de la API de MediCitas.
//
// Aquí se cablea todo: pool de PostgreSQL, stores de cada módulo de dominio,
// caché de disponibilidad (Redis) y cliente de la Admin API de Keycloak.
// El resto del código no abre conexiones ni lee configuración: solo usa lo
// que este archivo inyecta.
package main

import (
	"context"
	"database/sql"
	"log"
	"net/http"
	"os"
	"time"

	"medicitas/api/internal/agenda"
	"medicitas/api/internal/auditoria"
	"medicitas/api/internal/catalogo"
	"medicitas/api/internal/citas"
	"medicitas/api/internal/clinicas"
	"medicitas/api/internal/disponibilidad"
	"medicitas/api/internal/httpapi"
	"medicitas/api/internal/identidad"
	"medicitas/api/internal/notas"
	"medicitas/api/internal/operacion"
	"medicitas/api/internal/pacientes"
	"medicitas/api/internal/platform/keycloak"
	"medicitas/api/internal/platform/postgres"
)

func main() {
	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}

	if err := postgres.Open(); err != nil {
		log.Fatalf("postgres: %v", err)
	}
	db := postgres.DB()

	wireStores(db)

	// Caché de disponibilidad (RF7). Los handlers consultan GetOrLoad si Redis
	// arrancó; si no, calculan desde PostgreSQL. Config inválida es fatal.
	// Una caída de Redis solo deshabilita la caché.
	if cacheRuntime, err := disponibilidad.NewCacheFromEnv(context.Background(), db); err != nil {
		if disponibilidad.IsCacheConfigError(err) {
			log.Fatalf("redis: configuración inválida: %v", err)
		}
		log.Printf("redis: caché de disponibilidad deshabilitada: %v", err)
	} else {
		disponibilidad.SetCache(cacheRuntime.Cache)
		defer cacheRuntime.Close()
		log.Printf("redis: caché de disponibilidad habilitada en %s (db %d)", cacheRuntime.Addr, cacheRuntime.DB)
	}

	// Identidad: la Admin API de Keycloak (RF1/RF2) es la misma que usa el seed.
	keycloak.SetAdmin(keycloak.NewFromEnv())

	// La invalidación por servicio (RF3/RF4) necesita el catálogo, y el
	// catálogo necesita invalidar la disponibilidad. Se inyecta la función
	// para que los dos módulos no dependan el uno del otro.
	disponibilidad.SetProfesionalesPorServicio(
		func(ctx context.Context, clinica, servicioID string) ([]string, error) {
			store := catalogo.CurrentServiceStore()
			if store == nil {
				return nil, nil
			}
			return store.ProfesionalesDelServicio(ctx, clinica, servicioID)
		},
	)

	srv := &http.Server{
		Addr:              ":" + port,
		Handler:           httpapi.NewRouter(),
		ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout:       30 * time.Second,
		WriteTimeout:      30 * time.Second,
		IdleTimeout:       120 * time.Second,
	}
	if err := srv.ListenAndServe(); err != nil {
		log.Fatalf("servidor HTTP: %v", err)
	}
}

// wireStores inyecta en cada módulo de dominio su store sobre PostgreSQL.
func wireStores(db *sql.DB) {
	identidad.SetUserStore(identidad.NewPGUserStore(db))
	identidad.SetUserAdminStore(identidad.NewPGUserAdminStore(db))
	clinicas.SetClinicStore(clinicas.NewPGClinicStore(db))
	catalogo.SetServiceStore(catalogo.NewPGServiceStore(db))
	catalogo.SetProfessionalStore(catalogo.NewPGProfessionalStore(db))
	agenda.SetScheduleStore(agenda.NewPGScheduleStore(db))
	agenda.SetBlockStore(agenda.NewPGBlockStore(db))
	disponibilidad.SetDisponibilidadStore(disponibilidad.NewPGDisponibilidadStore(db))
	disponibilidad.SetLoader(disponibilidad.NewLoader(disponibilidad.CurrentDisponibilidadStore()))
	citas.SetAppointmentStore(citas.NewPGAppointmentStore(db))
	pacientes.SetPatientStore(pacientes.NewPGPatientStore(db))
	notas.SetNotaStore(notas.NewPGNotaStore(db))
	operacion.SetAgendaStore(operacion.NewPGAgendaStore(db))
	operacion.SetStatsStore(operacion.NewPGStatsStore(db))
	auditoria.SetStore(auditoria.NewPGAuditStore(db))
}

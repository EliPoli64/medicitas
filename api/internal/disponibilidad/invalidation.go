package disponibilidad

// Invalidación de la caché de disponibilidad. Los handlers de este módulo y
// las pruebas siguen llamando estas funciones; la implementación vive en
// availabilitycache para que el resto de dominios no importe este paquete.

import (
	"context"

	"medicitas/api/internal/platform/availabilitycache"
)

// InvalidateAgenda publica un epoch nuevo para la agenda indicada.
func InvalidateAgenda(ctx context.Context, clinica, profesionalID string) error {
	return availabilitycache.InvalidateAgenda(ctx, clinica, profesionalID)
}

// LogInvalidationFailure deja evidencia del fallo sin alterar la respuesta HTTP.
func LogInvalidationFailure(err error) { availabilitycache.LogInvalidationFailure(err) }

// ProfesionalesPorServicio lista los profesionales habilitados para un servicio.
type ProfesionalesPorServicio = availabilitycache.ProfesionalesPorServicio

// SetProfesionalesPorServicio inyecta el listador de profesionales por servicio.
func SetProfesionalesPorServicio(fn ProfesionalesPorServicio) {
	availabilitycache.SetProfesionalesPorServicio(fn)
}

// InvalidateAgendasPorServicio publica un epoch nuevo por cada profesional del servicio.
func InvalidateAgendasPorServicio(ctx context.Context, clinica, servicioID string) {
	availabilitycache.InvalidateAgendasPorServicio(ctx, clinica, servicioID)
}

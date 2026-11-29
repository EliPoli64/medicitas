package availabilitycache

// Invalidación de la caché de disponibilidad después de mutar una agenda.
//
// La fuente de verdad es PostgreSQL. Por eso la invalidación se ejecuta
// únicamente cuando el store ya confirmó la mutación. Si Redis falla, el
// cambio en PostgreSQL sigue confirmado: la respuesta HTTP debe reflejar el
// éxito de la mutación y el fallo de caché se registra para observarlo.
//
// El alcance de InvalidateAgenda es (clínica, profesional): publica un epoch
// nuevo y deja inalcanzables todas las entradas de datos de esa agenda, sin
// importar servicio, fecha o paso.

import (
	"context"
	"fmt"
	"log"
)

// active es la caché inyectada al arrancar (nil si Redis no respondió).
var active *Cache

// SetActive inyecta la caché (arranque o tests). nil = caché deshabilitada.
func SetActive(c *Cache) { active = c }

// Active devuelve la caché activa (nil si está deshabilitada).
func Active() *Cache { return active }

// ProfesionalesPorServicio lista los profesionales habilitados para un
// servicio. Lo inyecta el arranque para invalidar las agendas afectadas sin
// que este paquete dependa del catálogo.
type ProfesionalesPorServicio func(ctx context.Context, clinica, servicioID string) ([]string, error)

var profesionalesPorServicio ProfesionalesPorServicio

// SetProfesionalesPorServicio inyecta el listador de profesionales por servicio.
func SetProfesionalesPorServicio(fn ProfesionalesPorServicio) {
	profesionalesPorServicio = fn
}

// InvalidateAgenda publica un epoch nuevo para la agenda indicada. Devuelve
// nil cuando la caché está deshabilitada, de modo que los handlers no
// necesitan distinguir ese caso.
//
// El contexto de la petición se desacopla de su cancelación: si el cliente se
// desconecta después del COMMIT, la invalidación igual debe intentarse. La
// caché acota la escritura con Config.OpTimeout.
func InvalidateAgenda(ctx context.Context, clinica, profesionalID string) error {
	c := active
	if c == nil {
		return nil
	}

	ctx = context.WithoutCancel(ctx)
	if err := c.InvalidateAgenda(ctx, clinica, profesionalID); err != nil {
		return fmt.Errorf("invalidar agenda %s/%s: %w", clinica, profesionalID, err)
	}
	return nil
}

// LogInvalidationFailure deja evidencia del fallo sin alterar la respuesta
// HTTP. Un error de invalidación no revierte el COMMIT y no debe presentarse
// como un fallo de la mutación.
func LogInvalidationFailure(err error) {
	if err != nil {
		log.Printf("cache: no se pudo invalidar la disponibilidad: %v", err)
	}
}

// InvalidateAgendasPorServicio publica un epoch nuevo para cada profesional
// habilitado para el servicio en la clínica. Si falla la consulta de
// asociaciones o una invalidación individual, se registra pero no se altera la
// respuesta HTTP.
func InvalidateAgendasPorServicio(ctx context.Context, clinica, servicioID string) {
	if active == nil || profesionalesPorServicio == nil {
		return
	}

	profesionales, err := profesionalesPorServicio(ctx, clinica, servicioID)
	if err != nil {
		log.Printf("cache: no se pudieron listar profesionales del servicio %s/%s: %v", clinica, servicioID, err)
		return
	}
	for _, pid := range profesionales {
		LogInvalidationFailure(InvalidateAgenda(ctx, clinica, pid))
	}
}

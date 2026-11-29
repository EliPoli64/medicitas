// Package audit contiene los primitivos de RF18 que varios dominios registran
// en la misma transacción que el hecho (notas clínicas y contactos).
// La consulta de la bitácora (RF19) vive en el dominio auditoria.
package audit

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"strings"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/identidad"
	"medicitas/api/internal/platform/httpx"
)

const (
	AccionLectura   = "lectura"
	AccionEscritura = "escritura"

	EntidadContactoPaciente = "contacto_paciente"
	EntidadNotaClinica      = "nota_clinica"
)

// Actor identifica al usuario auditable. Siempre proviene del contexto
// autenticado (DomainUser + requestId), nunca del cuerpo de la petición.
type Actor struct {
	UsuarioID string
	IdpSub    string
	RequestID string
}

// Evento es un hecho de RF18.
type Evento struct {
	Accion     string         // lectura | escritura
	Entidad    string         // contacto_paciente | nota_clinica
	EntidadID  string         // id del objeto tocado (vacío si aplica a varios)
	PacienteID string         // "sobre cuál paciente"
	Metadata   map[string]any // nunca valores sensibles: tipos, estados, ids
}

// Execer es *sql.DB (lecturas) o *sql.Tx (escrituras en la transacción del hecho).
type Execer interface {
	ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
}

// Recorder guarda eventos de lectura. Las escrituras no pasan por aquí:
// se insertan en la transacción del hecho con Insert.
type Recorder interface {
	Registrar(ctx context.Context, clinicaIdent string, actor Actor, evs ...Evento) error
}

var recorder Recorder

// SetRecorder inyecta el registrador de lecturas (arranque o tests).
func SetRecorder(r Recorder) { recorder = r }

// CurrentRecorder devuelve el registrador activo (nil si no hay).
func CurrentRecorder() Recorder { return recorder }

// Insert registra un evento en "Auditoria".
func Insert(ctx context.Context, ex Execer, clinicaIdent string, actor Actor, ev Evento) error {
	meta := map[string]any{}
	for k, v := range ev.Metadata {
		meta[k] = v
	}
	metaJSON, err := json.Marshal(meta)
	if err != nil {
		return fmt.Errorf("codificar metadata: %w", err)
	}
	_, err = ex.ExecContext(ctx, `
INSERT INTO "Auditoria" (
  "clinicaId", "usuarioId", "idpSub", "accion", "entidad",
  "entidadId", "pacienteId", "requestId", "metadata"
) VALUES (
  (SELECT "id" FROM "Clinica" WHERE "identificador" = $1),
  $2, $3, $4, $5, $6, $7, $8, $9::jsonb
)`,
		clinicaIdent,
		uuidOrNil(actor.UsuarioID),
		strings.TrimSpace(actor.IdpSub),
		ev.Accion,
		ev.Entidad,
		uuidOrNil(ev.EntidadID),
		uuidOrNil(ev.PacienteID),
		uuidOrNil(actor.RequestID),
		string(metaJSON),
	)
	if err != nil {
		return fmt.Errorf("registrar auditoría: %w", err)
	}
	return nil
}

func uuidOrNil(s string) any {
	s = strings.TrimSpace(s)
	if s == "" {
		return nil
	}
	return s
}

// ActorFromContext arma el actor auditable. Va después de loadDomainUser.
func ActorFromContext(c *gin.Context) Actor {
	du, ok := identidad.DomainUserFromContext(c)
	if !ok {
		return Actor{RequestID: httpx.RequestIDFromContext(c)}
	}
	return Actor{
		UsuarioID: du.UsuarioID,
		IdpSub:    du.IdpSub,
		RequestID: httpx.RequestIDFromContext(c),
	}
}

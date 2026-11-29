package identidad

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"net/http"

	"github.com/gin-gonic/gin"

	"medicitas/api/internal/permisos"
	"medicitas/api/internal/platform/httpx"
	"medicitas/api/internal/platform/postgres"
)

const ctxDomainUserKey = "domainUser"

var (
	ErrUserNotFound = errors.New("usuario no registrado")
	ErrUserInactive = errors.New("usuario inactivo")
)

// DomainUser es la fila de dominio ligada al JWT via idpSub (fuente de verdad del tenant).
type DomainUser struct {
	UsuarioID            string  `json:"usuarioId"`
	IdpSub               string  `json:"idpSub"`
	Activo               bool    `json:"activo"`
	ClinicaIdentificador *string `json:"clinicaIdentificador"` // null si adm plataforma
	ClinicaID            *string `json:"-"`                    // uuid; alimenta app.clinica_id
	RolCodigo            string  `json:"rolCodigo"`            // código BD (adm_plataforma, …)
}

// UserStore abstrae el lookup para tests sin Postgres.
type UserStore interface {
	FindByIdpSub(ctx context.Context, idpSub string) (DomainUser, error)
}

type pgUserStore struct {
	db *sql.DB
}

func newPGUserStore(database *sql.DB) *pgUserStore {
	return &pgUserStore{db: database}
}

func (s *pgUserStore) FindByIdpSub(ctx context.Context, idpSub string) (DomainUser, error) {
	const q = `
SELECT u."id"::text, u."idpSub", u."activo",
       c."identificador", r."codigo", u."clinicaId"::text
FROM "Usuario" u
LEFT JOIN "Clinica" c ON c."id" = u."clinicaId"
JOIN "Rol" r ON r."id" = u."rolId"
WHERE u."idpSub" = $1`

	var u DomainUser
	var clinica sql.NullString
	var clinicaID sql.NullString
	err := postgres.Queryer(ctx, s.db).QueryRowContext(ctx, q, idpSub).Scan(
		&u.UsuarioID, &u.IdpSub, &u.Activo, &clinica, &u.RolCodigo, &clinicaID,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return DomainUser{}, ErrUserNotFound
	}
	if err != nil {
		return DomainUser{}, fmt.Errorf("consultar usuario: %w", err)
	}
	if clinica.Valid {
		s := clinica.String
		u.ClinicaIdentificador = &s
	}
	if clinicaID.Valid {
		id := clinicaID.String
		u.ClinicaID = &id
	}
	if !u.Activo {
		return u, ErrUserInactive
	}
	return u, nil
}

// userStore es el store global (inyectable en tests).
var userStore UserStore

// LoadDomainUser resuelve Usuario por JWT.sub (= idpSub). Va después de AuthRequired.
func LoadDomainUser() gin.HandlerFunc {
	return func(c *gin.Context) {
		id, ok := IdentityFromContext(c)
		if !ok || id.Sub == "" {
			c.AbortWithStatusJSON(http.StatusUnauthorized, gin.H{"error": "token inválido o ausente"})
			return
		}
		if userStore == nil {
			c.AbortWithStatusJSON(http.StatusServiceUnavailable, gin.H{"error": "almacén de usuarios no disponible"})
			return
		}
		ctx, release, err := postgres.BindRLS(c.Request.Context(), postgres.DB(), id.Sub)
		if err != nil {
			httpx.AbortRLS(c)
			return
		}
		c.Request = c.Request.WithContext(ctx)
		defer release()
		du, err := userStore.FindByIdpSub(c.Request.Context(), id.Sub)
		if errors.Is(err, ErrUserNotFound) {
			c.AbortWithStatusJSON(http.StatusForbidden, gin.H{"error": "usuario no registrado en el sistema"})
			return
		}
		if errors.Is(err, ErrUserInactive) {
			c.AbortWithStatusJSON(http.StatusForbidden, gin.H{"error": "usuario inactivo"})
			return
		}
		if err != nil {
			c.AbortWithStatusJSON(http.StatusInternalServerError, gin.H{"error": "no se pudo resolver el usuario"})
			return
		}
		if err := postgres.ApplyTenantGUC(c.Request.Context(), du.ClinicaID, du.RolCodigo); err != nil {
			httpx.AbortRLS(c)
			return
		}
		if err := assertClinicaClaimAligned(id, du); err != nil {
			c.AbortWithStatusJSON(http.StatusForbidden, gin.H{"error": err.Error()})
			return
		}
		c.Set(ctxDomainUserKey, du)
		c.Next()
	}
}

// assertClinicaClaimAligned: la clínica de dominio es Postgres. Si el claim JWT
// trae clinica_id y no coincide con la BD, se rechaza (I5 / token desfasado).
func assertClinicaClaimAligned(id Identity, du DomainUser) error {
	claim := id.ClinicaID
	var domain string
	if du.ClinicaIdentificador != nil {
		domain = *du.ClinicaIdentificador
	}
	if claim == "" {
		return nil // sin claim: se usa solo BD (o plataforma sin clínica)
	}
	if claim != domain {
		return fmt.Errorf("clínica del token no coincide con el usuario registrado")
	}
	return nil
}

// Secure encadena permiso del JWT, Usuario de dominio y permiso del rol en Postgres.
// El permiso efectivo es la intersección: el token no puede ampliar "Rol"."codigo".
func Secure(op permisos.Operation) []gin.HandlerFunc {
	return []gin.HandlerFunc{RequirePerm(op), LoadDomainUser(), RequireDomainPerm(op)}
}

// RequireDomainPerm rechaza la operación si el rol de la BD no la concede (RF17).
func RequireDomainPerm(op permisos.Operation) gin.HandlerFunc {
	return func(c *gin.Context) {
		du, ok := DomainUserFromContext(c)
		if !ok {
			c.AbortWithStatusJSON(http.StatusInternalServerError, gin.H{"error": "usuario de dominio no disponible"})
			return
		}
		if !permisos.CanCodigoBD(du.RolCodigo, op) {
			c.AbortWithStatusJSON(http.StatusForbidden, gin.H{"error": "sin permiso para esta operación"})
			return
		}
		c.Next()
	}
}

func DomainUserFromContext(c *gin.Context) (DomainUser, bool) {
	v, ok := c.Get(ctxDomainUserKey)
	if !ok {
		return DomainUser{}, false
	}
	u, ok := v.(DomainUser)
	return u, ok
}

// Package testsupport reúne las utilidades compartidas por las pruebas de
// los módulos de dominio: llaves RSA y servidor JWKS de prueba, emisión de
// tokens, helpers HTTP y dobles de los almacenes.
//
// Vive en internal/ (no en un _test.go) porque lo consumen pruebas de varios
// paquetes. No importa ningún módulo de dominio: solo la plataforma
// (identidad, keycloak), de modo que ningún ciclo de importación aparezca.
package testsupport

import (
	"context"
	"testing"


	"medicitas/api/internal/auditoria"
	"medicitas/api/internal/testsupport/keys"
	"medicitas/api/internal/identidad"
	"medicitas/api/internal/platform/keycloak"
)

// Alias de las utilidades de llaves y HTTP (paquete keys, sin dependencias
// del proyecto para que ningún test quede en un ciclo).
type (
	// Keys es un par RSA de un solo uso con su servidor JWKS.
	Keys = keys.Keys
)

const (
	// Kid es el identificador de la llave RSA de prueba.
	Kid = keys.Kid
	// Issuer es el issuer (iss) de los tokens de prueba.
	Issuer = keys.Issuer
)

// NewKeys genera un par RSA de prueba.
var NewKeys = keys.NewKeys

// DoGet ejecuta una petición GET con token opcional.
var DoGet = keys.DoGet

// DoJSON ejecuta una petición con cuerpo JSON y token opcional.
var DoJSON = keys.DoJSON

// WithIssuer apunta la validación de tokens al JWKS de prueba y devuelve la
// función de restauración.
func WithIssuer(t *testing.T, jwksURL string) {
	t.Helper()
	restore := identidad.SetJWKSConfig(Issuer, jwksURL)
	t.Cleanup(restore)
}

// AdmClinicaUser es el usuario de dominio de un administrador de clínica.
func AdmClinicaUser() map[string]identidad.DomainUser {
	clinica := "clinica-norte"
	return map[string]identidad.DomainUser{
		"test-user": {
			UsuarioID: "u-adm", IdpSub: "test-user", Activo: true,
			ClinicaIdentificador: &clinica, RolCodigo: "adm_clinica",
		},
	}
}

// RecepUser es el usuario de dominio de un recepcionista.
func RecepUser() map[string]identidad.DomainUser {
	clinica := "clinica-norte"
	return map[string]identidad.DomainUser{
		"test-user": {
			UsuarioID: "u-recep", IdpSub: "test-user", Activo: true,
			ClinicaIdentificador: &clinica, RolCodigo: "recepcion",
		},
	}
}

// ProfUser es el usuario de dominio de un profesional.
func ProfUser(usuarioID string) map[string]identidad.DomainUser {
	clinica := "clinica-norte"
	return map[string]identidad.DomainUser{
		"test-user": {
			UsuarioID: usuarioID, IdpSub: "test-user", Activo: true,
			ClinicaIdentificador: &clinica, RolCodigo: "profesional",
		},
	}
}

// PlatAdminUser es el usuario de dominio de un administrador de plataforma
// (sin clínica).
func PlatAdminUser() map[string]identidad.DomainUser {
	return map[string]identidad.DomainUser{
		"test-user": {
			UsuarioID: "u-plat", IdpSub: "test-user", Activo: true,
			ClinicaIdentificador: nil, RolCodigo: "adm_plataforma",
		},
	}
}

// FakeIdentityAdmin es un doble de la Admin API de Keycloak. Registra lo que
// se le pide para que las pruebas verifiquen la compensación de RF1/RF2.
type FakeIdentityAdmin struct {
	// Created guarda los usuarios creados.
	Created []keycloak.NewIDPUser
	// Sub es el sub que devuelve CreateUser (vacío = "sub-nuevo").
	Sub string
	// Err inyecta un fallo en CreateUser.
	Err error
	// Deleted guarda los subs eliminados (compensación).
	Deleted []string
	// DelErr inyecta un fallo en DeleteUser.
	DelErr error
	// RolesSet registra el rol de realm aplicado a cada sub.
	RolesSet map[string]string
	// EnabledSet registra el estado aplicado a cada sub.
	EnabledSet map[string]bool
	// SetErr inyecta un fallo en SetRealmRole / SetEnabled.
	SetErr error
}

// CreateUser registra el alta y devuelve el sub.
func (f *FakeIdentityAdmin) CreateUser(_ context.Context, u keycloak.NewIDPUser) (string, error) {
	f.Created = append(f.Created, u)
	if f.Err != nil {
		return "", f.Err
	}
	if f.Sub == "" {
		return "sub-nuevo", nil
	}
	return f.Sub, nil
}

// DeleteUser registra la baja (compensación).
func (f *FakeIdentityAdmin) DeleteUser(_ context.Context, sub string) error {
	f.Deleted = append(f.Deleted, sub)
	return f.DelErr
}

// SetRealmRole registra el rol aplicado.
func (f *FakeIdentityAdmin) SetRealmRole(_ context.Context, sub, roleName string) error {
	if f.RolesSet == nil {
		f.RolesSet = map[string]string{}
	}
	f.RolesSet[sub] = roleName
	return f.SetErr
}

// SetEnabled registra el estado aplicado.
func (f *FakeIdentityAdmin) SetEnabled(_ context.Context, sub string, enabled bool) error {
	if f.EnabledSet == nil {
		f.EnabledSet = map[string]bool{}
	}
	f.EnabledSet[sub] = enabled
	return f.SetErr
}

// FakeUserStore implementa identidad.UserStore con usuarios en memoria.
type FakeUserStore struct {
	// BySub mapea el "sub" del token al usuario de dominio.
	BySub map[string]identidad.DomainUser
	// Err inyecta un fallo en la consulta.
	Err error
}

// FindByIdpSub devuelve el usuario de dominio del "sub" del token.
func (f *FakeUserStore) FindByIdpSub(_ context.Context, idpSub string) (identidad.DomainUser, error) {
	if f.Err != nil {
		return identidad.DomainUser{}, f.Err
	}
	u, ok := f.BySub[idpSub]
	if !ok {
		return identidad.DomainUser{}, identidad.ErrUserNotFound
	}
	if !u.Activo {
		return u, identidad.ErrUserInactive
	}
	return u, nil
}


// FakeAuditStore es un doble de la bitácora: registra los eventos y devuelve
// las entradas que se le configuren.
type FakeAuditStore struct {
	// Eventos son los hechos registrados (lecturas).
	Eventos []auditoria.Evento
	// Actores son los actores de cada registro.
	Actores []auditoria.Actor
	// RegErr inyecta un fallo en Registrar.
	RegErr error
	// Entradas es lo que devuelve Listar.
	Entradas []auditoria.BitacoraEntrada
	// ListarErr inyecta un fallo en Listar.
	ListarErr error
	// GotClinica es la clínica de la última llamada.
	GotClinica string
	// GotFiltro es el filtro de la última consulta.
	GotFiltro auditoria.BitacoraFiltro
}

// Registrar guarda los eventos.
func (f *FakeAuditStore) Registrar(_ context.Context, clinicaIdent string, actor auditoria.Actor, evs ...auditoria.Evento) error {
	if f.RegErr != nil {
		return f.RegErr
	}
	f.GotClinica = clinicaIdent
	for _, ev := range evs {
		f.Eventos = append(f.Eventos, ev)
		f.Actores = append(f.Actores, actor)
	}
	return nil
}

// Listar devuelve las entradas configuradas.
func (f *FakeAuditStore) Listar(_ context.Context, clinicaIdent string, filtro auditoria.BitacoraFiltro) ([]auditoria.BitacoraEntrada, error) {
	f.GotClinica = clinicaIdent
	f.GotFiltro = filtro
	if f.ListarErr != nil {
		return nil, f.ListarErr
	}
	if f.Entradas == nil {
		return []auditoria.BitacoraEntrada{}, nil
	}
	return f.Entradas, nil
}

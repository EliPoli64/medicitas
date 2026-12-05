package keycloak

// Cliente de la Admin API de Keycloak disponible para los módulos de dominio.
//
// RF1 (alta de clínica) y RF2 (gestión de usuarios) necesitan provisionar
// identidades antes de escribir en Postgres: "Usuario"."idpSub" es NOT NULL y
// UNIQUE, así que la fila de dominio no se puede crear sin el sub.
//
// El cliente se inyecta una vez en el arranque (cmd/server) y lo consultan los
// dominios con Admin(). En los tests se sustituye por un doble.

// admin es el cliente activo (nil hasta el arranque).
var admin IdentityAdmin

// SetAdmin fija el cliente de la Admin API (arranque o tests).
func SetAdmin(a IdentityAdmin) { admin = a }

// Admin devuelve el cliente activo (nil si no hay).
func Admin() IdentityAdmin { return admin }

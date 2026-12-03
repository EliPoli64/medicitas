#!/usr/bin/env bash
# EL-5 / E2-10: datos sintéticos listos para la capa analítica.
# Envoltorio idempotente sobre el seed existente: lo ejecuta y comprueba los
# invariantes que necesita la demo (>=3 clínicas, varias especialidades,
# varios periodos y pacientes/contactos sintéticos). El extractor no lee
# Paciente ni ContactoPaciente; el contrato E0-1 lo prueba en test_extraccion.
#
# Uso: ./scripts/etapa2-datos.sh
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

if [ ! -f .env ]; then
  echo "falta .env (cp .env.example .env)" >&2
  exit 1
fi

# Carga .env sin ejecutar el contenido (mismo criterio que etapa2-test.sh).
while IFS= read -r linea || [ -n "$linea" ]; do
  linea="${linea%$'\r'}"
  case "$linea" in
    ''|\#*) continue ;;
  esac
  export "${linea%%=*}=${linea#*=}"
done < .env

: "${POSTGRES_USER:=medicitas}"
: "${POSTGRES_DB:=medicitas}"

echo "== semilla (idempotente) =="
docker compose run --rm --build seed

echo "== invariantes de los datos sintéticos =="
# Una sola fila con los conteos que exige EL-5. Los periodos se cuentan por
# mes de atención en la zona de la clínica, no por UTC. Se mira solo la semilla
# (los tres identificadores del seed): el OLTP compartido puede tener clínicas
# de prueba de Etapa 1 y el ETL nunca lee Paciente/ContactoPaciente.
consulta="
WITH semilla AS (
  SELECT \"id\" FROM \"Clinica\"
  WHERE \"identificador\" IN ('clinica-norte', 'clinica-centro', 'clinica-sur')
)
SELECT
  (SELECT count(*) FROM semilla) || '|' ||
  (SELECT count(DISTINCT s.\"especialidadId\")
     FROM \"Servicio\" s JOIN semilla c ON s.\"clinicaId\" = c.\"id\"
     WHERE s.\"activo\") || '|' ||
  (SELECT count(DISTINCT date_trunc('month', c.\"inicio\" AT TIME ZONE 'America/Costa_Rica'))
     FROM \"Cita\" c JOIN semilla cl ON c.\"clinicaId\" = cl.\"id\") || '|' ||
  (SELECT count(*) FROM \"Cita\" c JOIN semilla cl ON c.\"clinicaId\" = cl.\"id\") || '|' ||
  (SELECT count(*) FROM \"Paciente\" WHERE \"identificacion\" LIKE 'PAC-%') || '|' ||
  (SELECT count(*)
     FROM \"ContactoPaciente\" cp JOIN \"Paciente\" p ON cp.\"pacienteId\" = p.\"id\"
     WHERE p.\"identificacion\" LIKE 'PAC-%'
       AND (cp.\"valor\" LIKE '%@example.test' OR cp.\"valor\" LIKE '%@example.com'));
"

resumen="$(docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ON_ERROR_STOP=1 -tAc "$consulta" | tr -d '\r')"

IFS='|' read -r clinicas especialidades periodos citas pacientes_sinteticos contactos_sinteticos <<< "$resumen"

fallos=0
comprobar_minimo() {
  local nombre="$1" valor="$2" minimo="$3"
  if [ "$valor" -lt "$minimo" ]; then
    echo "FALLA: $nombre=$valor (mínimo $minimo)" >&2
    fallos=$((fallos + 1))
  fi
}

comprobar_minimo "clínicas" "$clinicas" 3
comprobar_minimo "especialidades" "$especialidades" 3
comprobar_minimo "periodos (meses con citas)" "$periodos" 2
comprobar_minimo "citas" "$citas" 1
comprobar_minimo "pacientes sintéticos PAC-*" "$pacientes_sinteticos" 3
comprobar_minimo "contactos @example.*" "$contactos_sinteticos" 3

if [ "$fallos" -ne 0 ]; then
  echo "Datos sintéticos incompletos: $fallos invariante(s) roto(s)." >&2
  exit 1
fi

printf 'OK: %s clínicas, %s especialidades, %s periodos, %s citas; %s pacientes PAC-* y %s contactos sintéticos.\n' \
  "$clinicas" "$especialidades" "$periodos" "$citas" "$pacientes_sinteticos" "$contactos_sinteticos"

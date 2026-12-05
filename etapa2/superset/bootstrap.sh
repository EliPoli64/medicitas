#!/usr/bin/env bash
# Arranque idempotente de Superset (MA-2). Sin clics manuales.
# Requiere el binario `superset` en PATH (contenedor del servicio superset, E0-5).

set -euo pipefail

SUPERSET_ADMIN_USERNAME="${SUPERSET_ADMIN_USERNAME:-admin}"
SUPERSET_ADMIN_PASSWORD="${SUPERSET_ADMIN_PASSWORD:-admin}"
SUPERSET_ADMIN_EMAIL="${SUPERSET_ADMIN_EMAIL:-admin@localhost}"
SUPERSET_ADMIN_FIRSTNAME="${SUPERSET_ADMIN_FIRSTNAME:-Admin}"
SUPERSET_ADMIN_LASTNAME="${SUPERSET_ADMIN_LASTNAME:-MediCitas}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSETS_DIR="${SUPERSET_ASSETS_DIR:-${SCRIPT_DIR}/assets}"

# I-05 (revisión crítica): fail-closed con la clave de ejemplo. El laboratorio
# local la permite solo si lo declara explícito en su .env.
if [ "${SUPERSET_ADMIN_PASSWORD}" = "admin" ] && [ "${PERMITIR_CLAVES_EJEMPLO:-0}" != "1" ]; then
  echo "bootstrap: SUPERSET_ADMIN_PASSWORD=admin (clave de ejemplo); define una clave real o exporta PERMITIR_CLAVES_EJEMPLO=1 (solo laboratorio local)." >&2
  exit 1
fi

if ! command -v superset >/dev/null 2>&1; then
  echo "bootstrap: superset no está en PATH; ejecutar dentro del contenedor superset (E0-5)." >&2
  exit 3
fi

mkdir -p /data/superset
python - <<'PY'
import sqlite3
con = sqlite3.connect("/data/superset/superset.db")
con.execute("PRAGMA journal_mode=WAL")
con.close()
PY

echo "bootstrap: superset db upgrade"
superset db upgrade

echo "bootstrap: usuario admin (${SUPERSET_ADMIN_USERNAME})"
if superset fab create-admin \
  --username "${SUPERSET_ADMIN_USERNAME}" \
  --firstname "${SUPERSET_ADMIN_FIRSTNAME}" \
  --lastname "${SUPERSET_ADMIN_LASTNAME}" \
  --email "${SUPERSET_ADMIN_EMAIL}" \
  --password "${SUPERSET_ADMIN_PASSWORD}"; then
  echo "bootstrap: admin creado."
else
  echo "bootstrap: create-admin omitido (usuario ya existe u otro error tolerado)."
fi

echo "bootstrap: superset init"
superset init

echo "bootstrap: conexión Hive analitica"
python "${SCRIPT_DIR}/crear_conexion.py"

echo "bootstrap: dashboard E2-9"
python "${SCRIPT_DIR}/crear_dashboard.py"

shopt -s nullglob
zips=("${ASSETS_DIR}"/*.zip)
shopt -u nullglob

if ((${#zips[@]} == 0)); then
  echo "bootstrap: sin .zip; el dashboard lo crea crear_dashboard.py."
else
  for zip_path in "${zips[@]}"; do
    echo "bootstrap: importando ${zip_path}"
    if superset import-dashboards -p "${zip_path}"; then
      continue
    fi
    work_dir="$(mktemp -d)"
    unzip -q -o "${zip_path}" -d "${work_dir}"
    superset import-directory "${work_dir}"
    rm -rf "${work_dir}"
  done
fi

echo "bootstrap: RLS por clínica (E2-10)"
python "${SCRIPT_DIR}/aplicar_rls.py"

echo "bootstrap: listo."
exit 0
#!/usr/bin/env bash
# Flujo MA-1/E2-11: un solo `compose up --build -d` → salud.
# El warehouse arranca vacío: lo puebla el DAG (I-1). La fixture E0-3 solo
# vive en pruebas del control, no en el arranque normal (decisión D2).
# El job spark de extracción sigue en el perfil etl.
# Uso: ./scripts/etapa2-up.sh
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

if [ ! -f .env ]; then
  echo "falta .env (cp .env.example .env)" >&2
  exit 1
fi

if grep -Eq '^(AIRFLOW_ADMIN_PASSWORD|SUPERSET_ADMIN_PASSWORD)=admin$' .env; then
  echo "AVISO: las consolas usan admin/admin. Están en 127.0.0.1, pero cambia" >&2
  echo "       esas claves en .env antes de compartir la máquina (E2-10)." >&2
  # I-05: el laboratorio declara el permiso explícito; fuera de aquí el
  # arranque se niega a crear el admin con la clave de ejemplo.
  export PERMITIR_CLAVES_EJEMPLO="${PERMITIR_CLAVES_EJEMPLO:-1}"
fi

echo "== compose up --build -d =="
docker compose up --build -d

echo "== espera salud =="
docker compose up -d --wait \
  db redis keycloak api \
  metastore-db hive-metastore spark-thrift superset airflow

echo "OK: Etapa 1 y 2 arriba (spark de jobs queda en el perfil etl; warehouse vacío hasta correr el DAG)."
echo "Pruebas: ./scripts/etapa2-test.sh"
echo "Jobs:    docker compose --profile etl run --rm spark python -m jobs.extraccion.extraer --lote auto"

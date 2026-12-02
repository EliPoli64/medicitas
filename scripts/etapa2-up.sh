#!/usr/bin/env bash
# Arranque Etapa 1 + Etapa 2. El job spark sigue en el perfil etl.
# Uso: ./scripts/etapa2-up.sh
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

if [ ! -f .env ]; then
  echo "falta .env (cp .env.example .env)" >&2
  exit 1
fi

echo "== compose up --build -d =="
docker compose up --build -d

echo "== espera salud =="
docker compose up -d --wait \
  db redis keycloak api \
  metastore-db hive-metastore spark-thrift superset airflow

echo "== fixture analitica en Metastore (E2-7) =="
docker compose --profile etl run --rm spark python -m jobs.indicadores.publicar_fixture

echo "OK: Etapa 1 y 2 arriba (spark de jobs queda en el perfil etl)."
echo "Pruebas: ./scripts/etapa2-test.sh"
echo "Jobs:    docker compose --profile etl run --rm spark python -m jobs.extraccion.extraer --lote auto"

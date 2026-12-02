#!/usr/bin/env bash
# Arranque Etapa 1 + bootstrap ETL (etl-init) + imagen spark.
# Metastore/Thrift/Superset: pendientes del Compose del docente o del
# siguiente slice. Uso: ./scripts/etapa2-up.sh
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

if [ ! -f .env ]; then
  echo "falta .env (cp .env.example .env)" >&2
  exit 1
fi

echo "== compose up OLTP + etl-init =="
docker compose up --build -d db keycloak redis seed api etl-init

echo "== build spark (perfil etl) =="
docker compose --profile etl build spark

echo "OK: pila OLTP arriba; medicitas_etl con LOGIN; imagen spark lista."
echo "Pruebas: ./scripts/etapa2-test.sh"
echo "Jobs:    docker compose --profile etl run --rm spark python -m jobs.extraccion.extraer --lote auto"

#!/usr/bin/env bash
# Pruebas de Etapa 2 dentro del contenedor spark (Linux + JDK 17 + PySpark).
# Uso: ./scripts/etapa2-test.sh
# Requiere: Docker; construye spark si hace falta. No usa el host Windows.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

if [ ! -f .env ]; then
  echo "falta .env (cp .env.example .env)" >&2
  exit 1
fi

echo "== build spark (perfil etl) =="
docker compose --profile etl build spark

echo "== unittest en contenedor =="
docker compose --profile etl run --rm --no-deps spark \
  python -m unittest discover -s tests -v

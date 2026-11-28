#!/usr/bin/env bash
# Gate de MediCitas: lo que debe estar en verde antes de cada commit.
#   ./scripts/gate.sh                    vet + unitarias + integración (si la pila está arriba) + Etapa 2
#   ./scripts/gate.sh --sin-integracion  omite la integración aunque la pila esté arriba
# Funciona en Linux, macOS, WSL y Git Bash.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

SIN_INTEGRACION=0
[ "${1:-}" = "--sin-integracion" ] && SIN_INTEGRACION=1

paso() { printf '\n== %s ==\n' "$1"; }

# El puerto de Postgres que publica el compose (.env), no el 5432 por defecto
# de las pruebas: evita correr contra otra base del host (ver LESSONS.md).
if [ -f .env ]; then
  puerto="$(sed -n 's/^POSTGRES_PORT=//p' .env | tr -d '\r' | head -n1)"
  [ -n "$puerto" ] && export DB_PORT="${DB_PORT:-$puerto}"
fi
API_BASE="${API_BASE:-http://localhost:${API_PORT:-8080}}"

paso "go vet"
(cd api && go vet ./...)

paso "unitarias (sin Docker)"
(cd api && go test -count=1 ./...)

paso "integración"
if [ "$SIN_INTEGRACION" -eq 1 ]; then
  echo "OMITIDA (--sin-integracion)"
elif curl -fsS "$API_BASE/health" >/dev/null 2>&1; then
  (cd api && go test -tags=integration -count=1 ./...)
else
  echo "OMITIDA: la pila no responde en $API_BASE (docker compose up --build -d)"
fi

paso "Etapa 2 (control y contratos)"
PY="$(command -v python3 || command -v python || true)"
if [ -d etapa2/tests ] && [ -n "$PY" ]; then
  "$PY" -m unittest discover -s etapa2/tests -v
else
  echo "OMITIDA: no hay etapa2/tests o falta Python"
fi

printf '\nGATE: OK\n'

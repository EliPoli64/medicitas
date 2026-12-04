#!/usr/bin/env bash
# Gate de MediCitas: lo que debe estar en verde antes de cada commit.
#   ./scripts/gate.sh                    vet + unitarias + integración + Etapa 2
#   ./scripts/gate.sh --sin-integracion  omite la integración (parcial, explícito)
#   ./scripts/gate.sh --sin-etapa2       omite la suite Spark (parcial, explícito)
# Funciona en Linux, macOS, WSL y Git Bash.
#
# Un gate no puede decir OK si la integración o las pruebas Spark se omitieron
# sin pedirlo: la salida final lo marca NO DEMOSTRADO y sale distinto de 0.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

SIN_INTEGRACION=0
SIN_ETAPA2=0
for argumento in "$@"; do
  case "$argumento" in
    --sin-integracion) SIN_INTEGRACION=1 ;;
    --sin-etapa2) SIN_ETAPA2=1 ;;
    *) echo "opción desconocida: $argumento" >&2; exit 2 ;;
  esac
done

PARCIALES=()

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
  PARCIALES+=("integración")
elif curl -fsS "$API_BASE/health" >/dev/null 2>&1; then
  (cd api && go test -tags=integration -count=1 ./...)
else
  echo "OMITIDA: la pila no responde en $API_BASE (docker compose up --build -d)"
  PARCIALES+=("integración: la pila no responde en $API_BASE")
fi

paso "Etapa 2 (control y contratos)"
PY="$(command -v python3 || command -v python || true)"
if [ "$SIN_ETAPA2" -eq 1 ]; then
  echo "OMITIDA (--sin-etapa2)"
  PARCIALES+=("Etapa 2")
elif [ -d etapa2/tests ] && [ -n "$PY" ]; then
  set +e
  salida_etapa2="$("$PY" -m unittest discover -s etapa2/tests -v 2>&1)"
  codigo_etapa2=$?
  set -e
  printf '%s\n' "$salida_etapa2"
  if [ "$codigo_etapa2" -ne 0 ]; then
    echo "GATE: FALLA en Etapa 2" >&2
    exit "$codigo_etapa2"
  fi
  if printf '%s\n' "$salida_etapa2" | grep -Eq 'skipped=[1-9]'; then
    omitidas="$(printf '%s\n' "$salida_etapa2" | sed -n 's/.*skipped=\([0-9]*\).*/\1/p' | tail -n1)"
    PARCIALES+=("Etapa 2: ${omitidas:-varias} pruebas omitidas (usar scripts/etapa2-test.sh)")
  fi
else
  echo "OMITIDA: no hay etapa2/tests o falta Python"
  PARCIALES+=("Etapa 2")
fi

if [ "${#PARCIALES[@]}" -gt 0 ]; then
  printf '\nGATE: NO DEMOSTRADO — %s\n' "$(IFS='; '; echo "${PARCIALES[*]}")"
  exit 1
fi
printf '\nGATE: OK\n'

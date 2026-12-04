#!/usr/bin/env bash
# EL-7 / E2-12: benchmark reproducible de una consulta de indicadores.
# Corre dentro del servicio spark (Linux + JDK 17 + PySpark) y deja la tabla
# cruda y los planes EXPLAIN en docs/etapa2/rendimiento/.
#
# Uso: ./scripts/etapa2-bench.sh [--filas N] [--repeticiones N] [--regenerar]
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

if [ ! -f .env ]; then
  echo "falta .env (cp .env.example .env)" >&2
  exit 1
fi

echo "== build spark (perfil etl) =="
docker compose --profile etl build spark

echo "== benchmark E2-12 en el contenedor =="
docker compose --profile etl run --rm --no-deps \
  -v "$RAIZ/docs/etapa2:/resultados" \
  spark python -m jobs.indicadores.benchmark \
  --salida /resultados/rendimiento/mediciones.md \
  --planes /resultados/rendimiento/planes.txt \
  "$@"

# El contenedor escribe como root; los artefactos quedan en el repo del usuario.
for archivo in docs/etapa2/rendimiento/mediciones.md docs/etapa2/rendimiento/planes.txt; do
  if [ -f "$archivo" ]; then
    tmp="$(mktemp)"
    cat "$archivo" > "$tmp"
    rm -f "$archivo"
    cp "$tmp" "$archivo"
    rm -f "$tmp"
  fi
done

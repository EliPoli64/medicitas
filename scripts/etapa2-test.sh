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

while IFS= read -r linea || [ -n "$linea" ]; do
  linea="${linea%$'\r'}"
  case "$linea" in
    ''|\#*) continue ;;
  esac
  export "${linea%%=*}=${linea#*=}"
done < .env
# I-05: laboratorio de pruebas — permiso explícito para la clave de ejemplo.
: "${PERMITIR_CLAVES_EJEMPLO:=1}"
export PERMITIR_CLAVES_EJEMPLO
: "${SUPERSET_ADMIN_USERNAME:=admin}"
: "${SUPERSET_ADMIN_PASSWORD:=admin}"
: "${SUPERSET_ADMIN_EMAIL:=admin@localhost}"
: "${SUPERSET_CLINICA_NORTE_USERNAME:=clinica_norte}"
: "${SUPERSET_CLINICA_NORTE_PASSWORD:=clinica_norte}"
: "${SUPERSET_CLINICA_SUR_USERNAME:=clinica_sur}"
: "${SUPERSET_CLINICA_SUR_PASSWORD:=clinica_sur}"
: "${SUPERSET_CLINICA_CENTRO_USERNAME:=clinica_centro}"
: "${SUPERSET_CLINICA_CENTRO_PASSWORD:=clinica_centro}"
: "${SUPERSET_CLINICA_ESTE_USERNAME:=clinica_este}"
: "${SUPERSET_CLINICA_ESTE_PASSWORD:=clinica_este}"

echo "== build spark (perfil etl) =="
docker compose --profile etl build spark

echo "== build superset =="
docker compose build superset

echo "== metastore, thrift, superset, airflow y API (E2-11, E2-7, E2-6, CA2) =="
docker compose up -d --wait db keycloak api metastore-db hive-metastore spark-thrift superset airflow

echo "== control publicado por el pipeline real (I-3: procesar/publicar/registrar) =="
docker compose --profile etl run --rm --no-deps \
  -e E2_INFRA=1 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  spark \
  python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_E2_6_corrida_completa_concilia_y_publica -v

echo "== unittest en contenedor (infra, dashboard, aislamiento con E2_INFRA=1) =="
docker compose --profile etl run --rm --no-deps \
  -e E2_INFRA=1 \
  -e SUPERSET_ADMIN_USERNAME \
  -e SUPERSET_ADMIN_PASSWORD \
  -e SUPERSET_ADMIN_EMAIL \
  -e SUPERSET_CLINICA_NORTE_USERNAME \
  -e SUPERSET_CLINICA_NORTE_PASSWORD \
  -e SUPERSET_CLINICA_SUR_USERNAME \
  -e SUPERSET_CLINICA_SUR_PASSWORD \
  -e SUPERSET_CLINICA_ESTE_USERNAME \
  -e SUPERSET_CLINICA_ESTE_PASSWORD \
  -v /var/run/docker.sock:/var/run/docker.sock \
  spark \
  python -m unittest discover -s tests -v

echo "== etapa final: corrida DAG real con lote OLTP (E2_DAG_REAL=1) =="
docker compose --profile etl run --rm --no-deps \
  -e E2_INFRA=1 \
  -e E2_DAG_REAL=1 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  spark \
  python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_E2_6_corrida_dag_real_lote_oltp -v

echo "== etapa final: CA2 recorrido API -> DAG -> warehouse (E2_CA2=1) =="
docker compose --profile etl run --rm --no-deps \
  -e E2_INFRA=1 \
  -e E2_CA2=1 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  spark \
  python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_CA2_recorrido_api_a_warehouse -v

echo "== etapa final: SCD2 desde el OLTP (E2-5, con E2_CA2=1) =="
docker compose --profile etl run --rm --no-deps \
  -e E2_INFRA=1 \
  -e E2_CA2=1 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  spark \
  python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_E2_5_scd2_desde_el_oltp -v

echo "== etapa final: R3 schedule + retry Airflow (E2_AIRFLOW_R3=1) =="
docker compose --profile etl run --rm --no-deps \
  -e E2_INFRA=1 \
  -e E2_AIRFLOW_R3=1 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  spark \
  python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_E2_6_corrida_programada_reintenta_tras_falla -v

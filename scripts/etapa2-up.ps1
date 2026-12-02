# Flujo MA-1/E2-11: un solo `compose up --build -d` → salud → publicar_fixture.
# Pruebas con E2_INFRA: .\scripts\etapa2-test.ps1 (también republica el fixture).
# Uso (PowerShell): .\scripts\etapa2-up.ps1
# En Linux/macOS/Git Bash: ./scripts/etapa2-up.sh
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path .env)) {
    Write-Error 'falta .env (cp .env.example .env / Copy-Item .env.example .env)'
}

Write-Host '== compose up --build -d =='
docker compose up --build -d
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '== espera salud =='
docker compose up -d --wait db redis keycloak api metastore-db hive-metastore spark-thrift superset airflow
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '== fixture analitica en Metastore (E2-7) =='
docker compose --profile etl run --rm spark python -m jobs.indicadores.publicar_fixture
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host 'OK: Etapa 1 y 2 arriba (spark de jobs queda en el perfil etl).'
Write-Host 'Pruebas: .\scripts\etapa2-test.ps1   (o ./scripts/etapa2-test.sh)'
Write-Host 'Jobs:    docker compose --profile etl run --rm spark python -m jobs.extraccion.extraer --lote auto'

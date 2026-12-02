# Arranque Etapa 1 + bootstrap ETL (etl-init) + imagen spark.
# Uso (PowerShell): .\scripts\etapa2-up.ps1
# En Linux/macOS/Git Bash: ./scripts/etapa2-up.sh
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path .env)) {
    Write-Error 'falta .env (cp .env.example .env / Copy-Item .env.example .env)'
}

Write-Host '== compose up OLTP + etl-init =='
docker compose up --build -d db keycloak redis seed api etl-init
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '== build spark (perfil etl) =='
docker compose --profile etl build spark
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host 'OK: pila OLTP arriba; medicitas_etl con LOGIN; imagen spark lista.'
Write-Host 'Pruebas: .\scripts\etapa2-test.ps1   (o ./scripts/etapa2-test.sh)'
Write-Host 'Jobs:    docker compose --profile etl run --rm spark python -m jobs.extraccion.extraer --lote auto'

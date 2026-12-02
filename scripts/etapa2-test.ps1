# Pruebas de Etapa 2 dentro del contenedor spark.
# Uso (PowerShell): .\scripts\etapa2-test.ps1
# En Linux/macOS/Git Bash: ./scripts/etapa2-test.sh
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path .env)) {
    Write-Error 'falta .env (cp .env.example .env / Copy-Item .env.example .env)'
}

Write-Host '== build spark (perfil etl) =='
docker compose --profile etl build spark
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '== metastore y thrift (E2-11, E2-7) =='
docker compose up -d --wait metastore-db hive-metastore spark-thrift
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '== unittest en contenedor =='
docker compose --profile etl run --rm --no-deps -e E2_INFRA=1 -v /var/run/docker.sock:/var/run/docker.sock spark python -m unittest discover -s tests -v
exit $LASTEXITCODE

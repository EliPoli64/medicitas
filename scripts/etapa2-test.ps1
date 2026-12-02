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

Write-Host '== unittest en contenedor =='
docker compose --profile etl run --rm --no-deps spark python -m unittest discover -s tests -v
exit $LASTEXITCODE

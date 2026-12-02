# Pruebas de Etapa 2 dentro del contenedor spark.
# Uso (PowerShell): .\scripts\etapa2-test.ps1
# En Linux/macOS/Git Bash: ./scripts/etapa2-test.sh
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path .env)) {
    Write-Error 'falta .env (cp .env.example .env / Copy-Item .env.example .env)'
}

Get-Content .env | ForEach-Object {
    $linea = $_.Trim().TrimEnd("`r")
    if ($linea -eq '' -or $linea.StartsWith('#')) { return }
    $corte = $linea.IndexOf('=')
    if ($corte -lt 1) { return }
    Set-Item -Path "Env:$($linea.Substring(0, $corte).Trim())" -Value $linea.Substring($corte + 1).Trim()
}
if (-not $env:SUPERSET_ADMIN_USERNAME) { $env:SUPERSET_ADMIN_USERNAME = 'admin' }
if (-not $env:SUPERSET_ADMIN_PASSWORD) { $env:SUPERSET_ADMIN_PASSWORD = 'admin' }
if (-not $env:SUPERSET_ADMIN_EMAIL) { $env:SUPERSET_ADMIN_EMAIL = 'admin@localhost' }
if (-not $env:SUPERSET_CLINICA_NORTE_USERNAME) { $env:SUPERSET_CLINICA_NORTE_USERNAME = 'clinica_norte' }
if (-not $env:SUPERSET_CLINICA_NORTE_PASSWORD) { $env:SUPERSET_CLINICA_NORTE_PASSWORD = 'clinica_norte' }
if (-not $env:SUPERSET_CLINICA_SUR_USERNAME) { $env:SUPERSET_CLINICA_SUR_USERNAME = 'clinica_sur' }
if (-not $env:SUPERSET_CLINICA_SUR_PASSWORD) { $env:SUPERSET_CLINICA_SUR_PASSWORD = 'clinica_sur' }
if (-not $env:SUPERSET_CLINICA_ESTE_USERNAME) { $env:SUPERSET_CLINICA_ESTE_USERNAME = 'clinica_este' }
if (-not $env:SUPERSET_CLINICA_ESTE_PASSWORD) { $env:SUPERSET_CLINICA_ESTE_PASSWORD = 'clinica_este' }

Write-Host '== build spark (perfil etl) =='
docker compose --profile etl build spark
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '== build superset =='
docker compose build superset
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '== metastore, thrift y superset (E2-11, E2-7) =='
docker compose up -d --wait metastore-db hive-metastore spark-thrift superset
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '== unittest en contenedor =='
docker compose --profile etl run --rm --no-deps -e E2_INFRA=1 -e SUPERSET_ADMIN_USERNAME -e SUPERSET_ADMIN_PASSWORD -e SUPERSET_ADMIN_EMAIL -e SUPERSET_CLINICA_NORTE_USERNAME -e SUPERSET_CLINICA_NORTE_PASSWORD -e SUPERSET_CLINICA_SUR_USERNAME -e SUPERSET_CLINICA_SUR_PASSWORD -e SUPERSET_CLINICA_ESTE_USERNAME -e SUPERSET_CLINICA_ESTE_PASSWORD -v /var/run/docker.sock:/var/run/docker.sock spark python -m unittest discover -s tests -v
exit $LASTEXITCODE

# Pruebas de Etapa 2 dentro del contenedor spark.
# Uso (PowerShell): .\scripts\etapa2-test.ps1
# En Linux/macOS/Git Bash: ./scripts/etapa2-test.sh
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

# Docker escribe progreso en stderr; no debe disparar Stop en PowerShell.
function Invoke-DockerCompose {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & docker @args 2>&1 | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.ToString() }
            else { $_ }
        } | Write-Host
        return $LASTEXITCODE
    } finally { $ErrorActionPreference = $prev }
}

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
# I-05: laboratorio de pruebas — permiso explícito para la clave de ejemplo.
if (-not $env:PERMITIR_CLAVES_EJEMPLO) { $env:PERMITIR_CLAVES_EJEMPLO = '1' }
if (-not $env:SUPERSET_ADMIN_USERNAME) { $env:SUPERSET_ADMIN_USERNAME = 'admin' }
if (-not $env:SUPERSET_ADMIN_PASSWORD) { $env:SUPERSET_ADMIN_PASSWORD = 'admin' }
if (-not $env:SUPERSET_ADMIN_EMAIL) { $env:SUPERSET_ADMIN_EMAIL = 'admin@localhost' }
if (-not $env:SUPERSET_CLINICA_NORTE_USERNAME) { $env:SUPERSET_CLINICA_NORTE_USERNAME = 'clinica_norte' }
if (-not $env:SUPERSET_CLINICA_NORTE_PASSWORD) { $env:SUPERSET_CLINICA_NORTE_PASSWORD = 'clinica_norte' }
if (-not $env:SUPERSET_CLINICA_SUR_USERNAME) { $env:SUPERSET_CLINICA_SUR_USERNAME = 'clinica_sur' }
if (-not $env:SUPERSET_CLINICA_SUR_PASSWORD) { $env:SUPERSET_CLINICA_SUR_PASSWORD = 'clinica_sur' }
if (-not $env:SUPERSET_CLINICA_CENTRO_USERNAME) { $env:SUPERSET_CLINICA_CENTRO_USERNAME = 'clinica_centro' }
if (-not $env:SUPERSET_CLINICA_CENTRO_PASSWORD) { $env:SUPERSET_CLINICA_CENTRO_PASSWORD = 'clinica_centro' }
if (-not $env:SUPERSET_CLINICA_ESTE_USERNAME) { $env:SUPERSET_CLINICA_ESTE_USERNAME = 'clinica_este' }
if (-not $env:SUPERSET_CLINICA_ESTE_PASSWORD) { $env:SUPERSET_CLINICA_ESTE_PASSWORD = 'clinica_este' }

Write-Host '== build spark (perfil etl) =='
if ((Invoke-DockerCompose compose --profile etl build spark) -ne 0) { exit $LASTEXITCODE }

Write-Host '== build superset =='
if ((Invoke-DockerCompose compose build superset) -ne 0) { exit $LASTEXITCODE }

Write-Host '== metastore, thrift, superset, airflow y API (E2-11, E2-7, E2-6, CA2) =='
if ((Invoke-DockerCompose compose up -d --wait db keycloak api metastore-db hive-metastore spark-thrift superset airflow) -ne 0) { exit $LASTEXITCODE }

Write-Host '== control publicado por el pipeline real (I-3: procesar/publicar/registrar) =='
if ((Invoke-DockerCompose compose --profile etl run --rm --no-deps -e E2_INFRA=1 -v /var/run/docker.sock:/var/run/docker.sock spark python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_E2_6_corrida_completa_concilia_y_publica -v) -ne 0) { exit $LASTEXITCODE }

Write-Host '== unittest en contenedor (infra, dashboard, aislamiento con E2_INFRA=1) =='
if ((Invoke-DockerCompose compose --profile etl run --rm --no-deps -e E2_INFRA=1 -e SUPERSET_ADMIN_USERNAME -e SUPERSET_ADMIN_PASSWORD -e SUPERSET_ADMIN_EMAIL -e SUPERSET_CLINICA_NORTE_USERNAME -e SUPERSET_CLINICA_NORTE_PASSWORD -e SUPERSET_CLINICA_SUR_USERNAME -e SUPERSET_CLINICA_SUR_PASSWORD -e SUPERSET_CLINICA_ESTE_USERNAME -e SUPERSET_CLINICA_ESTE_PASSWORD -v /var/run/docker.sock:/var/run/docker.sock spark python -m unittest discover -s tests -v) -ne 0) { exit $LASTEXITCODE }

Write-Host '== etapa final: corrida DAG real con lote OLTP (E2_DAG_REAL=1) =='
if ((Invoke-DockerCompose compose --profile etl run --rm --no-deps -e E2_INFRA=1 -e E2_DAG_REAL=1 -v /var/run/docker.sock:/var/run/docker.sock spark python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_E2_6_corrida_dag_real_lote_oltp -v) -ne 0) { exit $LASTEXITCODE }

Write-Host '== etapa final: CA2 recorrido API -> DAG -> warehouse (E2_CA2=1) =='
if ((Invoke-DockerCompose compose --profile etl run --rm --no-deps -e E2_INFRA=1 -e E2_CA2=1 -v /var/run/docker.sock:/var/run/docker.sock spark python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_CA2_recorrido_api_a_warehouse -v) -ne 0) { exit $LASTEXITCODE }

Write-Host '== etapa final: SCD2 desde el OLTP (E2-5, con E2_CA2=1) =='
if ((Invoke-DockerCompose compose --profile etl run --rm --no-deps -e E2_INFRA=1 -e E2_CA2=1 -v /var/run/docker.sock:/var/run/docker.sock spark python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_E2_5_scd2_desde_el_oltp -v) -ne 0) { exit $LASTEXITCODE }

Write-Host '== etapa final: R3 schedule + retry Airflow (E2_AIRFLOW_R3=1) =='
if ((Invoke-DockerCompose compose --profile etl run --rm --no-deps -e E2_INFRA=1 -e E2_AIRFLOW_R3=1 -v /var/run/docker.sock:/var/run/docker.sock spark python -m unittest tests.test_infraestructura.CorridaCompletaE26.test_E2_6_corrida_programada_reintenta_tras_falla -v) -ne 0) { exit $LASTEXITCODE }
exit 0

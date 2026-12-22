<#
Abre Eike en esta compu, en modo prueba. La primera vez prepara todo; después tarda unos segundos.

  .\iniciar.cmd              solo en esta compu
  .\iniciar.cmd -Celular     también para celulares conectados al mismo wifi
#>
param(
    [switch]$Celular,
    [int]$Puerto = 8000,
    [int]$PuertoBase = 5433,
    [switch]$NoAbrir
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$env:PYTHONUTF8 = '1'

function Write-Paso($texto) { Write-Host "  $texto" -ForegroundColor Magenta }
function Stop-Con($texto) { Write-Host "`n  $texto`n" -ForegroundColor Red; exit 1 }
function Invoke-Programa($que) {
    & $args[0] @($args | Select-Object -Skip 1)
    if ($LASTEXITCODE -ne 0) { Stop-Con "No se pudo $que. Arriba está el motivo." }
}
function Test-Puerto($numero) {
    $c = New-Object Net.Sockets.TcpClient
    try { $c.Connect('127.0.0.1', $numero); $true } catch { $false } finally { $c.Close() }
}

Write-Host "`n  Eike, modo prueba`n" -ForegroundColor Green
$direccion = "http://localhost:$Puerto/dev/"
if (Test-Puerto $Puerto) {
    Write-Host "  Ya hay algo abierto en $direccion"
    if (-not $NoAbrir) { Start-Process $direccion }
    exit 0
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { Stop-Con 'Falta uv. Se instala con: winget install astral-sh.uv' }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Stop-Con 'Falta Node.js. Se instala con: winget install OpenJS.NodeJS.LTS' }

# 1. La base de datos, propia de esta carpeta: no toca ninguna otra que tengas.
if (-not (Test-Puerto $PuertoBase)) {
    $binarios = @(Get-Command pg_ctl -ErrorAction SilentlyContinue | ForEach-Object { Split-Path $_.Source })
    foreach ($disco in (Get-PSDrive -PSProvider FileSystem).Root) {
        $binarios += Get-ChildItem (Join-Path $disco 'Program Files\PostgreSQL\*\bin') -Directory -ErrorAction SilentlyContinue |
            Sort-Object { [int]($_.Parent.Name -replace '\D') } -Descending | ForEach-Object FullName
    }
    if (-not $binarios) { Stop-Con 'Falta PostgreSQL. Se instala con: winget install PostgreSQL.PostgreSQL.18' }
    $datos = Join-Path $PSScriptRoot '.datos\pg'
    $bin = $binarios[0]
    if (Test-Path "$datos\PG_VERSION") {
        # Los datos solo abren con la misma versión que los creó.
        $version = (Get-Content "$datos\PG_VERSION").Trim()
        $misma = $binarios | Where-Object { $_ -match "\\$version\\bin" } | Select-Object -First 1
        if ($misma) { $bin = $misma }
    }
    else {
        Write-Paso 'Preparando la base de datos'
        New-Item -ItemType Directory -Force '.datos' | Out-Null
        Invoke-Programa 'preparar la base' "$bin\initdb.exe" -D $datos -U eike -E UTF8 --locale=C --auth=trust | Out-Null
    }
    Write-Paso 'Abriendo la base de datos'
    $p = Start-Process "$bin\pg_ctl.exe" -PassThru -WindowStyle Hidden -ArgumentList @(
        'start', '-w', '-D', "`"$datos`"", '-l', "`"$PSScriptRoot\.datos\pg.log`"", '-o', "`"-p $PuertoBase -c listen_addresses=127.0.0.1`""
    )
    $p.WaitForExit()
    if (-not (Test-Puerto $PuertoBase)) { Stop-Con 'No abrió la base de datos. El motivo está en .datos\pg.log' }
    $hay = & "$bin\psql.exe" -h 127.0.0.1 -p $PuertoBase -U eike -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='eike'"
    if ($hay -ne '1') { Invoke-Programa 'crear la base' "$bin\createdb.exe" -h 127.0.0.1 -p $PuertoBase -U eike eike }
}
if ($PuertoBase -ne 5433) { $env:DATABASE_URL = "postgres://eike@127.0.0.1:$PuertoBase/eike" }

# 2. Los programas que usa
Write-Paso 'Revisando que esté todo instalado'
Invoke-Programa 'instalar las partes de Python' uv sync --quiet
if (-not (Test-Path 'lista\node_modules')) {
    Invoke-Programa 'instalar las partes de la lista' npm --prefix lista ci --no-audit --no-fund --loglevel=error
}
$hecha = Get-Item 'turnos\static\turnos\lista\lista.js' -ErrorAction SilentlyContinue
$cambio = Get-ChildItem 'lista\src' -Recurse -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $hecha -or $hecha.LastWriteTime -lt $cambio.LastWriteTime) {
    Write-Paso 'Armando la lista de la secretaria'
    Invoke-Programa 'armar la lista' npm --prefix lista run build --silent
}

# 3. Las tablas y los datos inventados
Write-Paso 'Cargando los datos de prueba'
Invoke-Programa 'preparar las tablas' uv run python manage.py migrate --verbosity 0
Invoke-Programa 'cargar los datos de prueba' uv run python manage.py datos_de_prueba --verbosity 0

$escucha = "127.0.0.1:$Puerto"
if ($Celular) {
    $ip = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | Select-Object -First 1 | ForEach-Object { $_.IPv4Address.IPAddress }
    if (-not $ip) { Stop-Con 'Esta compu no está conectada a ninguna red.' }
    $env:HOSTS = "localhost,127.0.0.1,$ip"
    $env:SITIO = "http://${ip}:$Puerto"
    $escucha = "0.0.0.0:$Puerto"
    Write-Host "`n  En el celular, con el mismo wifi:  http://${ip}:$Puerto/dev/" -ForegroundColor Green
    Write-Host '  Si Windows pregunta, permití las redes privadas.'
}
elseif ($Puerto -ne 8000) { $env:SITIO = "http://localhost:$Puerto" }
Write-Host "`n  Listo: $direccion" -ForegroundColor Green
Write-Host "  Para cerrarlo, apretá Ctrl + C en esta ventana.`n"
if (-not $NoAbrir) {
    Start-Job { param($d) Start-Sleep 4; Start-Process $d } -ArgumentList $direccion | Out-Null
}
uv run python manage.py runserver $escucha --noreload

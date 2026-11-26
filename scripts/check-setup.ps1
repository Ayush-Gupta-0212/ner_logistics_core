# Checks that every piece of the Windows install checklist (README) is in place,
# and says how to fix anything that is missing.
# Usage: double-click scripts\check-setup.cmd

$root = Split-Path -Parent $PSScriptRoot
$script:failures = 0

function Read-DotEnv([string]$path) {
    $values = @{}
    if (Test-Path $path) {
        foreach ($line in Get-Content $path) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
                $values[$Matches[1]] = $Matches[2].Trim("'", '"')
            }
        }
    }
    return $values
}

function Write-Check([bool]$ok, [string]$label, [string]$detail, [string]$fix) {
    if ($ok) {
        Write-Host ("[ok]      {0}  {1}" -f $label, $detail) -ForegroundColor Green
    } else {
        Write-Host ("[missing] {0}  {1}" -f $label, $detail) -ForegroundColor Red
        Write-Host "          fix: $fix"
        $script:failures++
    }
}

# .env
$envFile = Join-Path $root ".env"
Write-Check (Test-Path $envFile) ".env file" "" "In the repo folder run: Copy-Item .env.example .env"
$cfg = Read-DotEnv $envFile

# 1. PostgreSQL service and tools
$pgService = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue | Select-Object -First 1
Write-Check ($null -ne $pgService -and $pgService.Status -eq "Running") "PostgreSQL service" "$($pgService.Name)" `
    "Install PostgreSQL 17 (README step 1), or start its service in the Services app"

$pgBin = $cfg["PG_BIN"]
if (-not $pgBin -or -not (Test-Path (Join-Path $pgBin "psql.exe"))) {
    $found = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    $pgBin = if ($found) { $found.DirectoryName } else { $null }
}
$psql = if ($pgBin) { Join-Path $pgBin "psql.exe" } else { "" }
Write-Check ([bool]$psql -and (Test-Path $psql)) "psql.exe" "$pgBin" "Install PostgreSQL 17, then set PG_BIN in .env to its bin folder"

# 2. PostGIS bundle (ships osm2pgrouting)
$osm2 = $null
if ($pgBin) {
    $osm2 = Get-ChildItem (Split-Path $pgBin -Parent) -Recurse -Filter "osm2pgrouting.exe" -ErrorAction SilentlyContinue |
        Select-Object -First 1
}
Write-Check ($null -ne $osm2) "osm2pgrouting.exe (PostGIS bundle)" "$($osm2.FullName)" `
    "Run Stack Builder > Spatial Extensions > PostGIS bundle (README step 2)"

# 3. Project database with PostGIS + pgRouting
if ($psql -and (Test-Path $psql)) {
    $port = $cfg["DATABASE_PORT"]
    $user = $cfg["POSTGRES_USER"]
    $db = $cfg["POSTGRES_DB"]
    $env:PGPASSWORD = $cfg["POSTGRES_PASSWORD"]
    $out = & $psql -h localhost -p $port -U $user -d $db -tAc `
        "SELECT 'PostGIS ' || postgis_lib_version() || ', pgRouting ' || pgr_version()" 2>&1
    $dbOk = ($LASTEXITCODE -eq 0)
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    Write-Check $dbOk "project database + extensions" "$out" "Double-click scripts\create-database.cmd (README step 3)"
}

# 4. OSGeo4W (GDAL / GEOS for GeoDjango)
$osgeoRoot = if ($cfg["OSGEO4W_ROOT"]) { $cfg["OSGEO4W_ROOT"] } else { "C:\OSGeo4W" }
$gdalDll = Get-ChildItem (Join-Path $osgeoRoot "bin") -Filter "gdal*.dll" -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '^gdal\d+\.dll$' } | Select-Object -First 1
$gdalOk = ($null -ne $gdalDll) -or [bool]$cfg["GDAL_LIBRARY_PATH"]
Write-Check $gdalOk "GDAL (OSGeo4W)" "$($gdalDll.FullName)" "Install OSGeo4W with the Express option and tick GDAL (README step 4)"

# 6. Memurai (Redis-compatible) on port 6379
$memurai = Get-Service -Name "Memurai*" -ErrorAction SilentlyContinue | Select-Object -First 1
$redisUp = $false
$tcp = New-Object System.Net.Sockets.TcpClient
try { $tcp.Connect("127.0.0.1", 6379); $redisUp = $true } catch { $redisUp = $false } finally { $tcp.Close() }
Write-Check $redisUp "Redis-compatible server on port 6379" "$($memurai.Name) $($memurai.Status)" `
    "Install Memurai Developer (README step 6), or restart the Memurai service (it stops every 10 days)"

# 7. Python 3.12 virtual environment with the backend packages
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
$pyOk = $false
$pyDetail = ""
if (Test-Path $python) {
    $pyDetail = & $python -c "import sys, django, channels, celery, dotenv; print('Python', sys.version.split()[0], '/ Django', django.get_version())" 2>&1
    $pyOk = ($LASTEXITCODE -eq 0)
}
Write-Check $pyOk "backend Python environment" "$pyDetail" "Create backend\.venv and install requirements-dev.txt (README step 7)"

# 8. Frontend packages
Write-Check (Test-Path (Join-Path $root "frontend\node_modules")) "frontend packages" "" "In the frontend folder run: npm install (README step 8)"

Write-Host ""
if ($script:failures -eq 0) {
    Write-Host "Everything is installed. Next: README step 9 (migrate), then scripts\start-dev.cmd." -ForegroundColor Green
} else {
    Write-Host "$($script:failures) item(s) still missing. Fix them from the top down and run this again." -ForegroundColor Yellow
}
exit $script:failures

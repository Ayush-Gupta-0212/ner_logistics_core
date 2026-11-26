# Creates the project's database role, database and PostGIS/pgRouting extensions.
# Names and the dev password come from .env. The 'postgres' superuser password comes from
# POSTGRES_SUPERUSER_PASSWORD in .env; if that is empty, the script asks for it (never saved).
# Usage: double-click scripts\create-database.cmd (safe to run again)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Read-DotEnv([string]$path) {
    $values = @{}
    foreach ($line in Get-Content $path) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $values[$Matches[1]] = $Matches[2].Trim("'", '"')
        }
    }
    return $values
}

$cfg = Read-DotEnv (Join-Path $root ".env")
$pgBin = $cfg["PG_BIN"]
if (-not $pgBin -or -not (Test-Path (Join-Path $pgBin "psql.exe"))) {
    $found = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $found) { throw "psql.exe not found. Install PostgreSQL first (README step 1)." }
    $pgBin = $found.DirectoryName
}
$psql = Join-Path $pgBin "psql.exe"

$user = $cfg["POSTGRES_USER"]
$db = $cfg["POSTGRES_DB"]
$password = $cfg["POSTGRES_PASSWORD"].Replace("'", "''")
$port = $cfg["DATABASE_PORT"]

if ($cfg["POSTGRES_SUPERUSER_PASSWORD"]) {
    $env:PGPASSWORD = $cfg["POSTGRES_SUPERUSER_PASSWORD"]
} else {
    $secure = Read-Host "Password for the 'postgres' superuser (the one you chose when installing PostgreSQL)" -AsSecureString
    $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
}

$tmp = Join-Path $env:TEMP "ner-create-database.sql"
try {
    # Dev laptops only: the role is a superuser because Django's test run creates a fresh
    # test database and enables PostGIS in it, which needs superuser rights.
    $roleSql = @'
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{0}') THEN
    CREATE ROLE "{0}" LOGIN SUPERUSER PASSWORD '{1}';
  ELSE
    ALTER ROLE "{0}" LOGIN SUPERUSER PASSWORD '{1}';
  END IF;
END $$;
'@ -f $user, $password
    Set-Content -Path $tmp -Value $roleSql -Encoding ASCII
    & $psql -h localhost -p $port -U postgres -d postgres -v ON_ERROR_STOP=1 -q -f $tmp
    if ($LASTEXITCODE -ne 0) { throw "Could not create the role. Check the postgres password." }

    $exists = & $psql -h localhost -p $port -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$db'"
    if ($exists -ne "1") {
        & $psql -h localhost -p $port -U postgres -d postgres -v ON_ERROR_STOP=1 -q -c "CREATE DATABASE $db OWNER $user"
        if ($LASTEXITCODE -ne 0) { throw "Could not create database $db." }
    }

    Set-Content -Path $tmp -Encoding ASCII -Value @'
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgrouting;
SELECT 'PostGIS ' || postgis_lib_version() || ', pgRouting ' || pgr_version() AS installed;
'@
    & $psql -h localhost -p $port -U postgres -d $db -v ON_ERROR_STOP=1 -q -f $tmp
    if ($LASTEXITCODE -ne 0) {
        throw ("Could not enable PostGIS/pgRouting. Is the PostGIS bundle installed (README step 2)? " +
            "If the error says postgis-3.dll could not be loaded, run tools\windows\postgis-fix\install.cmd, then this script again.")
    }

    Write-Host "Database '$db' is ready for role '$user'." -ForegroundColor Green
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    Remove-Item $tmp -ErrorAction SilentlyContinue
}

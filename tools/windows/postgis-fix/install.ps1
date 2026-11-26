# Copies the brotli/nghttp2 DLLs that the PostGIS 3.7.0 bundle's libcurl.dll needs into PostgreSQL's bin folder.
# Re-launches itself with admin rights (one prompt), because Program Files is protected. See README.md.
param([string]$PgBin = "C:\Program Files\PostgreSQL\17\bin")

$names = "libbrotlicommon.dll", "libbrotlidec.dll", "libnghttp2-14.dll"
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $isAdmin) {
    Start-Process powershell -Verb RunAs -Wait -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -PgBin `"$PgBin`""
} else {
    foreach ($name in $names) {
        if (-not (Test-Path (Join-Path $PgBin $name))) {
            Copy-Item -Path (Join-Path $PSScriptRoot $name) -Destination $PgBin
        }
    }
    exit 0
}

$missing = $names | Where-Object { -not (Test-Path (Join-Path $PgBin $_)) }
if ($missing) {
    Write-Host "Not copied: $($missing -join ', '). Was the admin prompt declined?" -ForegroundColor Red
    exit 1
}
Write-Host "PostGIS fix installed. Now run scripts\create-database.cmd again." -ForegroundColor Green

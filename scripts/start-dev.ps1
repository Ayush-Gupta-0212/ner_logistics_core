# Starts every dev process in one Windows Terminal window, one tab each.
# PostgreSQL and Memurai run as Windows services, so they are not started here.
# Usage: double-click scripts\start-dev.cmd

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
$beatSchedule = Join-Path $env:TEMP "ner-celerybeat-schedule"

if (-not (Test-Path $python)) {
    Write-Host "Python environment not found: $python" -ForegroundColor Red
    Write-Host "Create it first (README, setup step 7), or run scripts\check-setup.cmd to see what is missing."
    exit 1
}
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "Frontend packages not installed. Run 'npm install' in the frontend folder first (README, setup step 8)." -ForegroundColor Red
    exit 1
}

$tabs = @(
    @{ Title = "backend"; Dir = $backend; Cmd = "& '$python' -m uvicorn config.asgi:application --reload --reload-dir apps --reload-dir config --port 8000" },
    @{ Title = "worker"; Dir = $backend; Cmd = "& '$python' -m celery -A config worker --pool=solo -l info" },
    @{ Title = "beat"; Dir = $backend; Cmd = "& '$python' -m celery -A config beat -l info --schedule '$beatSchedule'" },
    @{ Title = "frontend"; Dir = $frontend; Cmd = "npm.cmd run dev" }
    # Phase 4 adds: @{ Title = "simulator"; Dir = $backend; Cmd = "& '$python' manage.py run_simulator" }
)

# Each tab gets its command base64-encoded, so paths and quotes survive the hand-off to a new PowerShell.
function ConvertTo-EncodedCommand([string]$title, [string]$dir, [string]$cmd) {
    $script = "`$host.UI.RawUI.WindowTitle = '$title'; Set-Location '$dir'; $cmd"
    return [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))
}

$wt = Get-Command wt.exe -ErrorAction SilentlyContinue
if ($wt) {
    $parts = foreach ($tab in $tabs) {
        $encoded = ConvertTo-EncodedCommand $tab.Title $tab.Dir $tab.Cmd
        "new-tab --title $($tab.Title) --suppressApplicationTitle powershell -NoExit -NoProfile -ExecutionPolicy Bypass -EncodedCommand $encoded"
    }
    Start-Process $wt.Source -ArgumentList ($parts -join " ; ")
} else {
    # No Windows Terminal: fall back to one PowerShell window per process.
    foreach ($tab in $tabs) {
        $encoded = ConvertTo-EncodedCommand $tab.Title $tab.Dir $tab.Cmd
        Start-Process powershell -ArgumentList "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $encoded
    }
}

Write-Host "Started: $(($tabs | ForEach-Object { $_.Title }) -join ', ')." -ForegroundColor Green
Write-Host "Control tower: http://localhost:5173   API docs: http://localhost:8000/api/docs/"
Write-Host "To stop, close the tabs."

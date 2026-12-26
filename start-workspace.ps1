<#
.SYNOPSIS
  Starts the Centralized College Workspace ERP locally on Windows:
    - Event Manager API          -> http://127.0.0.1:5001
    - Certificate Automation API -> http://127.0.0.1:5002
    - Unified College ERP Portal -> http://127.0.0.1:8080

.PARAMETER BuildFrontends
  Rebuild both React frontends with ERP sub-path bases before starting.
#>
param(
  [switch]$BuildFrontends
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

if ($BuildFrontends -or -not (Test-Path "$Root\Event_management\frontend\dist\index.html")) {
  Write-Host "[1/2] Building Event Manager frontend..." -ForegroundColor Cyan
  Push-Location "$Root\Event_management\frontend"
  $env:VITE_BASE_PATH = "/modules/events/"
  $env:VITE_API_BASE_URL = "/api"
  npm run build
  Pop-Location
}

if ($BuildFrontends -or -not (Test-Path "$Root\certificate-automation\frontend\dist\index.html")) {
  Write-Host "[2/2] Building Certificate Automation frontend..." -ForegroundColor Cyan
  Push-Location "$Root\certificate-automation\frontend"
  $env:VITE_BASE_PATH = "/modules/certificates/"
  $env:VITE_API_BASE = "/api/ca"
  npm run build
  Pop-Location
}

$emPython = "$Root\Event_management\backend\venv\Scripts\python.exe"
$caPython = "$Root\certificate-automation\venv\Scripts\python.exe"

if (-not (Test-Path $emPython)) { throw "Event Manager venv python not found: $emPython" }
if (-not (Test-Path $caPython)) { throw "Certificate Automation venv python not found: $caPython" }

Write-Host ""
Write-Host "Checking for stale processes on ports 5001, 5002, 8080..." -ForegroundColor Gray
$existingPids = Get-NetTCPConnection -LocalPort 5001,5002,8080 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique
if ($existingPids) {
  Write-Host "Stopping previous listeners: $($existingPids -join ', ')" -ForegroundColor Yellow
  foreach ($procId in $existingPids) {
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
  }
  Start-Sleep -Seconds 1
}

Write-Host "Starting Centralized College Workspace ERP services..." -ForegroundColor Green
$env:FLASK_ENV = "production"
$emProc = Start-Process -FilePath $emPython -ArgumentList "run.py" -WorkingDirectory "$Root\Event_management\backend" -PassThru -NoNewWindow
$caProc = Start-Process -FilePath $caPython -ArgumentList "app.py" -WorkingDirectory "$Root\certificate-automation" -PassThru -NoNewWindow
Start-Sleep -Seconds 2
$gwProc = Start-Process -FilePath $emPython -ArgumentList "gateway.py" -WorkingDirectory "$Root\portal-shell" -PassThru -NoNewWindow

Write-Host ""
Write-Host "=============================================================" -ForegroundColor Cyan
Write-Host "  Unified College ERP Portal : http://127.0.0.1:8080" -ForegroundColor White
Write-Host "  Event Manager Backend      : http://127.0.0.1:5001 (internal)" -ForegroundColor Gray
Write-Host "  Certificate Auto. Backend  : http://127.0.0.1:5002 (internal)" -ForegroundColor Gray
Write-Host "  Press Ctrl+C to stop all services." -ForegroundColor Yellow
Write-Host "=============================================================" -ForegroundColor Cyan

try {
  while (-not $emProc.HasExited -and -not $caProc.HasExited -and -not $gwProc.HasExited) {
    Start-Sleep -Seconds 1
  }
} finally {
  Write-Host "`nStopping College Workspace ERP services..." -ForegroundColor Yellow
  foreach ($p in @($gwProc, $caProc, $emProc)) {
    if ($p -and -not $p.HasExited) {
      Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    }
  }
}

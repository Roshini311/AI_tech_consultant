# One-command local startup script for Windows PowerShell
$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RootDir

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[setup] Created .env from .env.example (running in AI_MODE=auto)" -ForegroundColor Yellow
}

if (-not (Test-Path "data")) {
    New-Item -ItemType Directory -Path "data" | Out-Null
}

$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[error] Python .venv not found. Run setup first (python -m venv .venv)." -ForegroundColor Red
    exit 1
}

Write-Host "Starting AI Tech Consultant services..." -ForegroundColor Cyan
Write-Host "  Task 1 (Knowledge Brain):  http://localhost:8001/docs"
Write-Host "  Task 2 (Inbox Agent):      http://localhost:8002/health"
Write-Host "  Task 3 (Meeting to Scope): http://localhost:8003/docs"
Write-Host "  Frontend Dashboard:        http://localhost:5173"
Write-Host "Press Ctrl+C to stop all services." -ForegroundColor DarkGray

$p1 = Start-Process -FilePath $VenvPython -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001" -WorkingDirectory (Join-Path $RootDir "task1-knowledge-brain") -PassThru -NoNewWindow
$p2 = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" -WorkingDirectory (Join-Path $RootDir "task2-inbox-agent") -PassThru -NoNewWindow
$p3 = Start-Process -FilePath $VenvPython -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8003" -WorkingDirectory (Join-Path $RootDir "task3-meeting-to-scope") -PassThru -NoNewWindow
$p4 = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" -WorkingDirectory (Join-Path $RootDir "frontend") -PassThru -NoNewWindow

try {
    Wait-Process -Id $p1.Id, $p2.Id, $p3.Id, $p4.Id
} finally {
    foreach ($p in @($p1, $p2, $p3, $p4)) {
        if ($p -and -not $p.HasExited) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    }
}

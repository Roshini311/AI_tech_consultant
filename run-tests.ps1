# Run all automated test suites across Task 1, Task 2, Task 3, and Frontend
$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"

Write-Host "`n=== Task 1: Knowledge Brain Tests ===" -ForegroundColor Cyan
Push-Location (Join-Path $RootDir "task1-knowledge-brain")
& $VenvPython -m pytest -v
$t1 = $LASTEXITCODE
Pop-Location

Write-Host "`n=== Task 2: Inbox Agent Tests ===" -ForegroundColor Cyan
Push-Location (Join-Path $RootDir "task2-inbox-agent")
npm test
$t2 = $LASTEXITCODE
Pop-Location

Write-Host "`n=== Task 3: Meeting to Scope Tests ===" -ForegroundColor Cyan
Push-Location (Join-Path $RootDir "task3-meeting-to-scope")
& $VenvPython -m pytest -v
$t3 = $LASTEXITCODE
Pop-Location

Write-Host "`n=== Frontend Build Check ===" -ForegroundColor Cyan
Push-Location (Join-Path $RootDir "frontend")
npm run build
$t4 = $LASTEXITCODE
Pop-Location

if ($t1 -ne 0 -or $t2 -ne 0 -or $t3 -ne 0 -or $t4 -ne 0) {
    Write-Host "`nSome tests failed! (T1=$t1, T2=$t2, T3=$t3, FE=$t4)" -ForegroundColor Red
    exit 1
}
Write-Host "`nAll test suites and builds passed!" -ForegroundColor Green

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Py = Join-Path $Root ".venv\Scripts\python.exe"

$p1 = Start-Process -FilePath $Py -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8001") -WorkingDirectory (Join-Path $Root "task1-knowledge-brain") -PassThru -NoNewWindow
$p2 = Start-Process -FilePath "node" -ArgumentList @("--import", "tsx", "src/index.ts") -WorkingDirectory (Join-Path $Root "task2-inbox-agent") -PassThru -NoNewWindow
$p3 = Start-Process -FilePath $Py -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8003") -WorkingDirectory (Join-Path $Root "task3-meeting-to-scope") -PassThru -NoNewWindow

function Wait-Health($url) {
    for ($i = 0; $i -lt 25; $i++) {
        try {
            return Invoke-RestMethod $url -TimeoutSec 2
        } catch {
            Start-Sleep -Milliseconds 800
        }
    }
    throw "Timed out waiting for $url"
}

try {
    $h1 = Wait-Health "http://127.0.0.1:8001/health"
    $h2 = Wait-Health "http://127.0.0.1:8002/health"
    $h3 = Wait-Health "http://127.0.0.1:8003/health"
    Write-Host "HEALTH1: status=$($h1.status) articles=$($h1.articles_active) chunks=$($h1.chunks_indexed)"
    Write-Host "HEALTH2: status=$($h2.status) emails=$($h2.emails_total)"
    Write-Host "HEALTH3: status=$($h3.status) projects=$($h3.projects_count)"

    # Live Task 2 -> Task 1 REST integration
    $emProc = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8002/emails/EM-001/process"
    Write-Host "TASK2->TASK1 EM-001: kb_status=$($emProc.kb_status) sources=$($emProc.draft.retrieved_source_references.Count)"

    # Live Task 3 -> Task 1 REST integration (Meeting A -> Approve -> Meeting C)
    $txtA = [System.IO.File]::ReadAllText((Join-Path $Root "sample-data\transcripts\meeting_a_website_search_mobile.txt"))
    $txtC = [System.IO.File]::ReadAllText((Join-Path $Root "sample-data\transcripts\meeting_c_followup_to_a.txt"))
    $bodyA = @{
        project_name = "IndustrialPartsDir Demo"
        client_name = "IndustrialPartsDir"
        meeting_label = "Meeting A"
        title = "Search, Filters & Mobile UX"
        is_followup = $false
        raw_transcript = $txtA
    } | ConvertTo-Json -Depth 5
    $resA = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8003/meetings/process" -ContentType "application/json; charset=utf-8" -Body ([System.Text.Encoding]::UTF8.GetBytes($bodyA))
    Write-Host "TASK3->TASK1 Meeting A: project=$($resA.project_id) reqs=$($resA.scope.confirmed_requirements.Count) likely_hrs=$($resA.estimates.total_likely_hours)"

    $appBody = @{ reviewer_name = "Demo Lead"; decision = "approved"; notes = "Approved baseline" } | ConvertTo-Json
    $null = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8003/scope-versions/$($resA.scope_version_id)/approve" -ContentType "application/json; charset=utf-8" -Body ([System.Text.Encoding]::UTF8.GetBytes($appBody))

    $bodyC = @{
        project_id = $resA.project_id
        meeting_label = "Meeting C"
        title = "Follow-up Revisions"
        is_followup = $true
        raw_transcript = $txtC
    } | ConvertTo-Json -Depth 5
    $resC = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8003/meetings/process" -ContentType "application/json; charset=utf-8" -Body ([System.Text.Encoding]::UTF8.GetBytes($bodyC))
    Write-Host "TASK3 Meeting C Diff: $($resC.change_report.summary) delta=$($resC.change_report.hours_delta_likely)h"

    # Run Task 2 & Task 3 evaluations against live Task 1 KB
    $ev2 = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8002/evaluation/run"
    Write-Host "TASK2 EVAL: cases=$($ev2.cases_evaluated) runs=$($ev2.total_runs) passed=$(($ev2.results | Where-Object { $_.passed }).Count)"

    $ev3 = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8003/evaluation/run"
    Write-Host "TASK3 EVAL: cases=$($ev3.cases_evaluated) runs=$($ev3.total_runs) passed=$(($ev3.results | Where-Object { $_.passed }).Count)"
} finally {
    foreach ($p in @($p1, $p2, $p3)) {
        if ($p -and -not $p.HasExited) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    }
}

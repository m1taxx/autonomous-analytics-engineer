# Run local QA once, or watch the current PR branch for new remote commits.
[CmdletBinding()]
param(
    [switch]$Watch,
    [switch]$Publish,
    [switch]$Quick,
    [switch]$Extended,
    [int]$PrNumber = 0,
    [switch]$NoBuild,
    [int]$PollSeconds = 60
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$branch = (git branch --show-current).Trim()
if ($LASTEXITCODE -ne 0 -or -not $branch) { throw "No current branch." }
$repo = "m1taxx/autonomous-analytics-engineer"
$pr = $PrNumber
if ($Quick -and $Extended) { throw "Choose Quick or Extended, not both." }
if ($Watch -and $NoBuild) { throw "Watch requires a fresh Docker build." }
if ($PollSeconds -lt 15) { throw "PollSeconds must be at least 15." }
if ($Publish -and -not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "Install/authenticate GitHub CLI first, or omit -Publish."
}
if ($Publish) {
    if ($pr -gt 0) {
        $prInfo = gh pr view $pr --repo $repo --json number,headRefName,state
    } else {
        $prInfo = gh pr view $branch --repo $repo --json number,headRefName,state
    }
    if ($LASTEXITCODE -ne 0) { throw "Cannot resolve PR for $branch." }
    $prInfo = $prInfo | ConvertFrom-Json
    if ($prInfo.headRefName -ne $branch -or $prInfo.state -ne "OPEN") {
        throw "Publication requires an open PR for the current branch."
    }
    $pr = $prInfo.number
}
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = (Get-Command python -ErrorAction Stop).Source
}
$lastRun = ""
$lastExit = 2
do {
    if ((git branch --show-current) -ne $branch) { throw "Branch changed." }
    # Avoid overwriting any local work; no hard reset, stash, or forced push.
    $changes = git status --porcelain --untracked-files=normal
    if ($LASTEXITCODE -ne 0 -or $changes) {
        throw "Working tree is not clean. Commit or save your work before QA."
    }
    git fetch origin $branch
    if ($LASTEXITCODE -ne 0) { throw "git fetch failed." }
    $remote = (git rev-parse FETCH_HEAD).Trim()
    $local = (git rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0) { throw "Cannot resolve branch head." }
    if ($remote -ne $local) {
        git merge-base --is-ancestor HEAD $remote
        if ($LASTEXITCODE -ne 0) {
            throw "Local and remote histories differ; refusing automatic merge."
        }
        git merge --ff-only $remote
        if ($LASTEXITCODE -ne 0) { throw "Fast-forward failed." }
    }
    $sha = (git rev-parse HEAD).Trim()
    if ($sha -ne $lastRun) {
        Write-Host "AAE QA: $sha"
        if (-not $NoBuild) {
            docker compose up -d --build
            if ($LASTEXITCODE -ne 0) { throw "Docker build/start failed." }
        }
        $ready = $false
        for ($i = 0; $i -lt 60; $i++) {
            try {
                $res = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" `
                    -UseBasicParsing -TimeoutSec 3
                if ($res.StatusCode -eq 200) { $ready = $true; break }
            } catch { Start-Sleep -Seconds 2 }
        }
        if (-not $ready) { throw "AAE API did not become healthy." }
        $qaArgs = @("scripts/auto_qa.py", "--commit", $sha, "--out", ".aae-qa")
        if ($Quick) { $qaArgs += "--quick" }
        if ($Extended) { $qaArgs += "--extended" }
        # Delete the previous report so a crash cannot publish a stale result.
        Remove-Item ".aae-qa/latest.json", ".aae-qa/latest.md" `
            -ErrorAction SilentlyContinue
        & $python @qaArgs
        $lastExit = $LASTEXITCODE
        if ($Publish -and (Test-Path ".aae-qa/latest.md") -and
            (Test-Path ".aae-qa/latest.json")) {
            $report = Get-Content ".aae-qa/latest.json" -Raw | ConvertFrom-Json
            if ($report.commit -eq $sha) {
                gh pr comment $pr --repo $repo --body-file ".aae-qa/latest.md"
                if ($LASTEXITCODE -ne 0) {
                    Write-Warning "Report saved locally; GitHub publication failed."
                }
            }
        }
        $lastRun = $sha
        Write-Host "QA finished (exit $lastExit). Report: .aae-qa/latest.md"
        if (-not $Watch) { break }
    }
    if ($Watch) { Start-Sleep -Seconds $PollSeconds }
} while ($Watch)
exit $lastExit

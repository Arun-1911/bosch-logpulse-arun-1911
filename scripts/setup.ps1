# One-time setup on Windows PowerShell: backend venv, frontend packages, datasets, database schema, ingestion.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 [-SkipData]
param([switch]$SkipData)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Host "== Backend (Python venv) =="
Push-Location "$root\backend"
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev]"
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
Pop-Location

Write-Host "== Frontend (npm) =="
Push-Location "$root\frontend"
npm ci
if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
Pop-Location

if (-not $SkipData) {
    Write-Host "== Datasets (official Zenodo archives, MD5-verified) =="
    & "$root\backend\.venv\Scripts\logpulse.exe" fetch all
    if ($LASTEXITCODE -ne 0) { throw "dataset fetch failed" }
}

& "$root\backend\.venv\Scripts\logpulse.exe" init-db
if (-not $SkipData) {
    Write-Host "== Ingest (parse raw logs into DuckDB) =="
    & "$root\backend\.venv\Scripts\logpulse.exe" ingest all
    if ($LASTEXITCODE -ne 0) { throw "ingest failed" }
    Write-Host "== Templates and analytics =="
    & "$root\backend\.venv\Scripts\logpulse.exe" analyse all
    if ($LASTEXITCODE -ne 0) { throw "analyse failed" }
    & "$root\backend\.venv\Scripts\logpulse.exe" fetch-annotations all
    if ($LASTEXITCODE -eq 0) { & "$root\backend\.venv\Scripts\logpulse.exe" evaluate-templates all }
    else { Write-Host "Template annotations not downloaded; accuracy check skipped." }
    Write-Host "== Anomaly detection =="
    & "$root\backend\.venv\Scripts\logpulse.exe" detect all
    if ($LASTEXITCODE -ne 0) { throw "detect failed" }
    & "$root\backend\.venv\Scripts\logpulse.exe" evaluate-detection all
    if ($LASTEXITCODE -ne 0) { throw "evaluate-detection failed" }
    Write-Host "== Correlation =="
    & "$root\backend\.venv\Scripts\logpulse.exe" correlate all
    if ($LASTEXITCODE -ne 0) { throw "correlate failed" }
    & "$root\backend\.venv\Scripts\logpulse.exe" evaluate-correlation all
    if ($LASTEXITCODE -ne 0) { throw "evaluate-correlation failed" }
    Write-Host "== Prediction =="
    & "$root\backend\.venv\Scripts\logpulse.exe" predict all
    if ($LASTEXITCODE -ne 0) { throw "predict failed" }
    & "$root\backend\.venv\Scripts\logpulse.exe" evaluate-prediction all
    if ($LASTEXITCODE -ne 0) { throw "evaluate-prediction failed" }
    Write-Host "== Root cause =="
    & "$root\backend\.venv\Scripts\logpulse.exe" rca all
    if ($LASTEXITCODE -ne 0) { throw "rca failed" }
    & "$root\backend\.venv\Scripts\logpulse.exe" evaluate-rca all
    if ($LASTEXITCODE -ne 0) { throw "evaluate-rca failed" }
}
Write-Host "Setup complete. Start the app with: scripts\dev.ps1"

# Run every automated check: backend lint + tests (with coverage), frontend typecheck + tests + build.
# -E2E also runs the Playwright end-to-end tests (synthetic data); add -Real to use the installed data.
param([switch]$E2E, [switch]$Real)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = "$root\backend\.venv\Scripts"

Push-Location "$root\backend"
& "$py\ruff.exe" check logpulse tests; if ($LASTEXITCODE) { throw "ruff failed" }
& "$py\python.exe" -m pytest --cov=logpulse --cov-report=term-missing; if ($LASTEXITCODE) { throw "pytest failed" }
Pop-Location

Push-Location "$root\frontend"
npm run typecheck; if ($LASTEXITCODE) { throw "typecheck failed" }
npm test; if ($LASTEXITCODE) { throw "vitest failed" }
npm run build; if ($LASTEXITCODE) { throw "build failed" }
if ($E2E) {
    if ($Real) { $env:E2E_REAL = "1" }
    npm run e2e; if ($LASTEXITCODE) { throw "end-to-end tests failed" }
}
Pop-Location
Write-Host "All checks passed."

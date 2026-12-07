# Run every automated check: backend lint + tests (with coverage), frontend typecheck + tests + build.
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
Pop-Location
Write-Host "All checks passed."

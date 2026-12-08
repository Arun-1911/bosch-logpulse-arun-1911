# Start the API (port 8000) and the dashboard (port 5173) in two windows.
$root = Split-Path -Parent $PSScriptRoot
Start-Process powershell -ArgumentList "-NoExit", "-Command", "& '$root\backend\.venv\Scripts\logpulse.exe' serve"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\frontend'; npm run dev"
Write-Host "API:       http://127.0.0.1:8000/docs"
Write-Host "Dashboard: http://localhost:5173"

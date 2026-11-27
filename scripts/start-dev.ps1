# DRIFTWISE Windows PowerShell Local Development Startup
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "=== Starting DRIFTWISE Backend & Frontend (Local Mode) ===" -ForegroundColor Cyan

if (-not (Test-Path "$Root\.env")) {
    Copy-Item "$Root\.env.example" "$Root\.env"
    Write-Host "Created .env from .env.example. Customize JWT_SECRET_KEY and admin password before production use." -ForegroundColor Yellow
}

$BackendDir = "$Root\backend"
$FrontendDir = "$Root\frontend"

Push-Location $BackendDir
& ".\.venv\Scripts\alembic.exe" upgrade head
Start-Process -FilePath "$BackendDir\.venv\Scripts\uvicorn.exe" -ArgumentList "app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory $BackendDir
Pop-Location

Push-Location $FrontendDir
Start-Process -FilePath "cmd.exe" -ArgumentList "/c npm run dev" -WorkingDirectory $FrontendDir
Pop-Location

Write-Host "Backend API & Docs: http://127.0.0.1:8000/docs" -ForegroundColor Green
Write-Host "Frontend Console:   http://127.0.0.1:5173" -ForegroundColor Green

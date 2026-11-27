# DRIFTWISE Automated Test Runner (Windows PowerShell)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Running Backend pytest Suite..." -ForegroundColor Cyan
Push-Location "$Root\backend"
& ".\.venv\Scripts\pytest.exe" -v app/tests/test_driftwise.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Pop-Location

Write-Host "Running Frontend Typecheck, Build & Vitest Suite..." -ForegroundColor Cyan
Push-Location "$Root\frontend"
cmd /c "npm run build"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
cmd /c "npm test"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Pop-Location

Write-Host "All DRIFTWISE Automated Tests Passed!" -ForegroundColor Green

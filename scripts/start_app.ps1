# Single-command launcher for HireOps
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "Starting HireOps on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process "http://127.0.0.1:8000"
& "$root\.venv\Scripts\uvicorn.exe" src.api.main:app --host 127.0.0.1 --port 8000

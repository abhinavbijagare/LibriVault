$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path '.env')) {
    throw 'Missing .env. Run .\scripts\setup_windows.ps1 first and configure it.'
}
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    throw 'Missing virtual environment. Run .\scripts\setup_windows.ps1 first.'
}

& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

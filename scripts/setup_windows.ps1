$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path '.env')) {
    Copy-Item '.env.example' '.env'
    Write-Host 'Created .env from .env.example. Edit it before starting the app.' -ForegroundColor Yellow
}

if (-not (Test-Path '.venv')) {
    py -3 -m venv .venv
}

& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host ''
Write-Host 'Python dependencies installed.' -ForegroundColor Green
Write-Host 'Next: start MySQL, set DATABASE_URL / SECRET_KEY / ADMIN_EMAIL / ADMIN_PASSWORD in .env,'
Write-Host 'then run .\scripts\run_windows.ps1'

# Starts Smart Attendance AI. Usage:  powershell -ExecutionPolicy Bypass -File .\run.ps1
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Virtual environment not found. Run .\install.ps1 first." -ForegroundColor Red
    exit 1
}
& $python -m streamlit run app.py

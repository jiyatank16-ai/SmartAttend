# Smart Attendance AI - one-step installer for Windows 11 (PowerShell)
# Usage:  powershell -ExecutionPolicy Bypass -File .\install.ps1
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

$version = $null
foreach ($v in "3.12", "3.11", "3.10") {
    py "-$v" --version 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { $version = $v; break }
}
if (-not $version) {
    Write-Host "Python 3.10, 3.11 or 3.12 (64-bit) is required. Install it from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'." -ForegroundColor Red
    exit 1
}
Write-Host "Using Python $version" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) { py "-$version" -m venv .venv }
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

& $python -m pip install --upgrade pip
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "Dependency installation failed." -ForegroundColor Red; exit 1 }
# face_recognition is installed without dependencies so pip does not compile dlib from source
& $python -m pip install face_recognition==1.3.0 --no-deps
if ($LASTEXITCODE -ne 0) { Write-Host "face_recognition installation failed." -ForegroundColor Red; exit 1 }

& $python -c "import face_recognition, cv2, streamlit; print('All packages imported successfully.')"
if ($LASTEXITCODE -ne 0) { Write-Host "Package check failed. See README.md > Troubleshooting." -ForegroundColor Red; exit 1 }

Write-Host "Installation complete. Start the app with:  .\run.ps1" -ForegroundColor Green

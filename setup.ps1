$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Clear-Host

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "       ScreenSense Installation" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

try {
    Write-Host "`n[1/5] Checking Python 3.12..." -ForegroundColor Yellow

    py -3.12 --version

    if ($LASTEXITCODE -ne 0) {
        throw "Please install Python 3.12 from https://www.python.org/downloads/"
    }

    Write-Host "`n[2/5] Preparing virtual environment..." -ForegroundColor Yellow

    if (-not (Test-Path ".venv\Scripts\python.exe")) {
        py -3.12 -m venv .venv

        if ($LASTEXITCODE -ne 0) {
            throw "Virtual environment creation failed."
        }
    }

    $python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

    Write-Host "`n[3/5] Installing dependencies..." -ForegroundColor Yellow

    & $python -m pip install --upgrade pip

    if ($LASTEXITCODE -ne 0) {
        throw "Pip upgrade failed."
    }

    & $python -m pip install -r requirements.txt

    if ($LASTEXITCODE -ne 0) {
        throw "Dependency installation failed."
    }

    Write-Host "`n[4/5] Checking external tools..." -ForegroundColor Yellow

    $missingTools = @()

    if ((Get-Command tesseract -ErrorAction SilentlyContinue) -or
        (Test-Path "$env:ProgramFiles\Tesseract-OCR\tesseract.exe")) {
        Write-Host "Tesseract OCR: Available" -ForegroundColor Green
    } else {
        Write-Host "Tesseract OCR: Not found" -ForegroundColor Red
        $missingTools += "Tesseract OCR"
    }

    if (Get-Command ffmpeg -ErrorAction SilentlyContinue) {
        Write-Host "FFmpeg: Available" -ForegroundColor Green
    } else {
        Write-Host "FFmpeg: Not found" -ForegroundColor Red
        $missingTools += "FFmpeg"
    }

    Write-Host "`n[5/5] Validating dependencies..." -ForegroundColor Yellow

    & $python -m pip check

    if ($LASTEXITCODE -ne 0) {
        throw "Dependency validation failed."
    }

    if ($missingTools.Count -gt 0) {
        Write-Host "`nPython setup completed." -ForegroundColor Green
        Write-Host "Missing external tools: $($missingTools -join ', ')" -ForegroundColor Yellow
        Write-Host "Install these tools before using all features."
        exit 1
    }

    Write-Host "`n========================================" -ForegroundColor Green
    Write-Host "ScreenSense installation successful!" -ForegroundColor Green
    Write-Host "========================================" -ForegroundColor Green

    Write-Host "`nUse Launch_ScreenSense.bat to start the application."
    exit 0

} catch {
    Write-Host "`nInstallation failed:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
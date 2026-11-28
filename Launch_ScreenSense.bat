@echo off
setlocal
cd /d "%~dp0"

title ScreenSense

if not exist ".venv\Scripts\python.exe" (
    echo ScreenSense is not installed.
    echo Please run Install_ScreenSense.bat first.
    pause
    exit /b 1
)

echo Starting ScreenSense...

".venv\Scripts\python.exe" -m src.screensense_app

if errorlevel 1 (
    echo.
    echo ScreenSense encountered an error.
    pause
    exit /b 1
)
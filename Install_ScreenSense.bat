@echo off
setlocal
cd /d "%~dp0"

title ScreenSense Installer

set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

if not exist "%PS_EXE%" (
    echo Windows PowerShell could not be located.
    pause
    exit /b 1
)

"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"

if errorlevel 1 (
    echo.
    echo Installation incomplete. Please check the messages above.
    pause
    exit /b 1
)

echo.
echo Installation completed successfully.
echo Double-click Launch_ScreenSense.bat to start ScreenSense.
pause
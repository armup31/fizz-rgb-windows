@echo off
setlocal
cd /d "%~dp0"

where pythonw >nul 2>&1
if %errorlevel% neq 0 (
    echo Python 3 is required. Install it from https://www.python.org/downloads/
    pause
    exit /b 1
)

start "" /B pythonw "%~dp0launcher.pyw" --tray --open-ui %*
endlocal

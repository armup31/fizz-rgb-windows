@echo off
setlocal
cd /d "%~dp0"
python -m fizz_win.cli autostart on
pause
endlocal

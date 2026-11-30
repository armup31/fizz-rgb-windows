@echo off
setlocal
cd /d "%~dp0"
python -m fizz_win.cli daemon stop
endlocal

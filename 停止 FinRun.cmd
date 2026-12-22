@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
echo FinRun  stop ...
set "FINRUN_PYTHON=python"
if exist ".venv\Scripts\python.exe" set "FINRUN_PYTHON=.venv\Scripts\python.exe"
"%FINRUN_PYTHON%" -X utf8 -B scripts\history_services.py stop --pretty
set "result=%errorlevel%"
pause
exit /b %result%

@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
echo FinRun  restart ...
python -X utf8 -B scripts\history_services.py restart --open --pretty
set "result=%errorlevel%"
pause
exit /b %result%

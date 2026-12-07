@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -m xylo.lift_check
pause

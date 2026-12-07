@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -m xylo.base_reference COM3
pause

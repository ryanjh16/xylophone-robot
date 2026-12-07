@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -m xylo.bar_hover
pause

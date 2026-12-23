@echo off
setlocal
cd /d "%~dp0"
if not exist settings.json (
 echo Run Setup.cmd first.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -X utf8 link_input.py
if errorlevel 1 pause

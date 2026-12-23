@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set "PATH=%LOCALAPPDATA%\agy\bin;%USERPROFILE%\.deno\bin;%APPDATA%\npm;%PATH%"
if not exist settings.json (
 echo Run Setup.cmd first.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -u study.py
if errorlevel 1 pause

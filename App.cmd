@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set "PATH=%LOCALAPPDATA%\agy\bin;%USERPROFILE%\.deno\bin;%APPDATA%\npm;%PATH%"
if not exist ".venv\Scripts\pythonw.exe" (
 echo Please run Setup.cmd first.
 pause
 exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -X utf8 app.py

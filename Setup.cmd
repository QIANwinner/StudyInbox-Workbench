@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set "PATH=%LOCALAPPDATA%\agy\bin;%USERPROFILE%\.deno\bin;%APPDATA%\npm;%PATH%"
if exist ".venv\Scripts\python.exe" goto deps
where py >nul 2>nul
if errorlevel 1 goto usepython
py -3 -m venv .venv
if not errorlevel 1 goto deps
:usepython
python -m venv .venv
if errorlevel 1 goto error
:deps
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --prefer-binary --upgrade -r requirements.txt
if errorlevel 1 goto error
where deno >nul 2>nul
if not errorlevel 1 goto config
echo YouTube may need Deno for JavaScript support.
where winget >nul 2>nul
if errorlevel 1 goto config
choice /C YN /M "Install Deno using winget for YouTube support"
if errorlevel 2 goto config
winget install --id DenoLand.Deno -e
echo Reopen the terminal after installation.
:config
".venv\Scripts\python.exe" -X utf8 study.py --setup
if errorlevel 1 goto error
pause
exit /b 0
:error
echo Setup incomplete. Check Python 3.11+, internet, Codex CLI login and AnkiConnect. See README.
pause
exit /b 1

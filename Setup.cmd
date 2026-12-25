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
echo [1/3] Installing lightweight core dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --prefer-binary --upgrade -r requirements-core.txt
if errorlevel 1 goto error

where ffmpeg >nul 2>nul
if not errorlevel 1 (
    echo [2/3] System ffmpeg detected in PATH; skipping 100 MB imageio-ffmpeg bundle.
    goto ask_asr
)
echo [2/3] No system ffmpeg found; installing bundled imageio-ffmpeg...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --prefer-binary --upgrade "imageio-ffmpeg>=0.5"
if errorlevel 1 goto error

:ask_asr
echo.
echo [3/3] Optional: Local Whisper ASR (~270 MB) is only needed for videos WITHOUT subtitles.
choice /C YN /D Y /T 15 /M "Install local Whisper speech transcription (faster-whisper)? [Default Y in 15s]"
if errorlevel 2 goto check_deno
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --prefer-binary --upgrade -r requirements-asr.txt
if errorlevel 1 goto error

:check_deno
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
echo Launching StudyInbox Workbench (built-in visual onboarding wizard)...
start "" ".venv\Scripts\pythonw.exe" -X utf8 app.py
exit /b 0

:error
echo Setup incomplete. Check Python 3.11+, internet, AI backend, and AnkiConnect. See README.
pause
exit /b 1

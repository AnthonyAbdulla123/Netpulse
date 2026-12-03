@echo off
cd /d "%~dp0"
title NetPulse
REM Optional: paste your Anthropic API key below to turn on the AI agent
set NETPULSE_KEY=PASTE_KEY_HERE
if not "%NETPULSE_KEY%"=="PASTE_KEY_HERE" set ANTHROPIC_API_KEY=%NETPULSE_KEY%

if exist .venv\Scripts\uvicorn.exe goto run

REM ---- pick a well-supported Python (3.13 / 3.12 / 3.11 preferred) ----
set PY=
for %%V in (3.13 3.12 3.11) do (
    if not defined PY ( py -%%V --version >nul 2>&1 && set PY=py -%%V )
)
if not defined PY ( py -3 --version >nul 2>&1 && set PY=py -3 )
if not defined PY ( python --version >nul 2>&1 && set PY=python )
if not defined PY (
    echo.
    echo  Python is not installed yet.
    echo  Install Python 3.13 from https://www.python.org/downloads/
    echo  and tick "Add python.exe to PATH", then run start.bat again.
    echo.
    pause
    exit /b
)

echo Using:
%PY% --version
echo Setting up NetPulse for the first time - about 1 minute...
if exist .venv rmdir /s /q .venv
%PY% -m venv .venv || (echo Could not create the virtual environment. & pause & exit /b)
.venv\Scripts\python.exe -m pip install --only-binary=:all: --progress-bar on -r requirements.txt
if errorlevel 1 (
    echo.
    echo Package install failed. Check your internet / antivirus and run start.bat again.
    rmdir /s /q .venv
    pause
    exit /b
)

:run
echo.
echo NetPulse is starting - your browser will open at http://localhost:8000
echo Keep this window open while you use NetPulse. Close it to stop.
start "" http://localhost:8000
.venv\Scripts\python.exe app.py
pause

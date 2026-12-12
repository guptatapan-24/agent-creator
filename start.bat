@echo off
rem Start the Agent Control Center, then open http://127.0.0.1:8000
rem Set your key first:   set REMAI_API_KEY=remai_sk_...
rem Or try it offline:     set ACC_MOCK=1
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
    echo Python 3.10 or newer is required. Install it from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" during setup.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    %PY% -m venv .venv || (pause & exit /b 1)
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || (pause & exit /b 1)

if "%REMAI_API_KEY%"=="" if not "%ACC_MOCK%"=="1" (
    echo WARNING: REMAI_API_KEY is not set. Agents will fail until you set it and restart.
)
echo Agent Control Center: http://127.0.0.1:8000   (press Ctrl+C to stop)
".venv\Scripts\python.exe" server.py
endlocal

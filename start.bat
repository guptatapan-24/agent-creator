@echo off
rem Start the Agent Control Center, then open http://127.0.0.1:8000
rem Settings (your REM AI key etc.) live in the .env file. It is created from .env.example on first run.
rem In PowerShell, run it as  .\start.bat
setlocal
cd /d "%~dp0"

rem ---- settings file
if not exist ".env" if exist ".env.example" (
    copy /y ".env.example" ".env" >nul
    echo Created .env from .env.example. Open it, set REMAI_API_KEY, then run this script again:
    echo     notepad .env
    echo ^(Starting anyway so you can look at the GUI.^)
    echo.
)

rem ---- find Python 3.10+ (tries the py launcher, then python, then python3)
set "PY="
call :try_python py -3
if not defined PY call :try_python python
if not defined PY call :try_python python3
if not defined PY goto :no_python
echo Using Python: %PY%

rem ---- virtual environment and dependencies (first run only takes a minute)
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    %PY% -m venv .venv
    if errorlevel 1 goto :fail
)
echo Installing/checking dependencies ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :fail

".venv\Scripts\python.exe" server.py
endlocal
exit /b 0

:try_python
rem %* is a candidate command; keep it if it runs and is version 3.10 or newer
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 3)" >nul 2>nul
if %errorlevel%==0 set "PY=%*"
exit /b 0

:no_python
echo.
echo Could not find Python 3.10 or newer. This is what was found on this computer:
echo.
where py >nul 2>nul
if errorlevel 1 (echo   py launcher : not installed) else (echo   py launcher : installed, it knows these Pythons: & py -0p)
where python >nul 2>nul
if errorlevel 1 (echo   python      : not on PATH) else (echo   python      : & where python & python --version)
echo.
where python 2>nul | findstr /i "WindowsApps" >nul
if not errorlevel 1 (
    echo NOTE: "python" in WindowsApps is only the Microsoft Store shortcut, not a real Python.
    echo.
)
echo How to fix:
echo   1. Install Python 3.12, either from https://www.python.org/downloads/
echo      ^(tick "Add python.exe to PATH" on the first screen^)
echo      or by running:   winget install -e --id Python.Python.3.12
echo   2. Close this window, open a NEW terminal, and run start.bat again.
echo.
pause
exit /b 1

:fail
echo.
echo Setup failed. See the messages above.
pause
exit /b 1

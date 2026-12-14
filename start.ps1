# Start the Agent Control Center, then open http://127.0.0.1:8000
# Settings (your REM AI key etc.) live in the .env file. It is created from .env.example on first run.
# If scripts are blocked, run once:  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot

# ---- settings file
if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example. Open it, set REMAI_API_KEY, then run this script again:" -ForegroundColor Yellow
    Write-Host "    notepad .env"
    Write-Host "(Starting anyway so you can look at the GUI.)"
    Write-Host ""
}

# ---- find Python 3.10+ (tries the py launcher, then python, then python3)
$check = "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 3)"
$pyExe = $null; $pyArgs = @()
foreach ($candidate in @("py -3", "python", "python3")) {
    $parts = $candidate -split " "
    if (-not (Get-Command $parts[0] -ErrorAction SilentlyContinue)) { continue }
    $extra = @($parts | Select-Object -Skip 1)
    & $parts[0] @extra -c $check 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { $pyExe = $parts[0]; $pyArgs = $extra; break }
}

if (-not $pyExe) {
    Write-Host ""
    Write-Host "Could not find Python 3.10 or newer. This is what was found on this computer:" -ForegroundColor Red
    if (Get-Command py -ErrorAction SilentlyContinue) {
        Write-Host "  py launcher : installed, it knows these Pythons:"; py -0p
    } else { Write-Host "  py launcher : not installed" }
    $pythons = @(Get-Command python -All -ErrorAction SilentlyContinue)
    if ($pythons.Count -gt 0) {
        foreach ($p in $pythons) { Write-Host "  python      : $($p.Source)" }
        if ($pythons[0].Source -like "*WindowsApps*") {
            Write-Host ""
            Write-Host "NOTE: 'python' in WindowsApps is only the Microsoft Store shortcut, not a real Python." -ForegroundColor Yellow
        }
    } else { Write-Host "  python      : not on PATH" }
    Write-Host ""
    Write-Host "How to fix:"
    Write-Host "  1. Install Python 3.12, either from https://www.python.org/downloads/"
    Write-Host "     (tick 'Add python.exe to PATH' on the first screen)"
    Write-Host "     or by running:   winget install -e --id Python.Python.3.12"
    Write-Host "  2. Close this window, open a NEW terminal, and run .\start.ps1 again."
    exit 1
}
Write-Host "Using Python: $pyExe $($pyArgs -join ' ')"

# ---- virtual environment and dependencies (first run only takes a minute)
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "Creating virtual environment in .venv ..."
    & $pyExe @pyArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Host "Could not create .venv" -ForegroundColor Red; exit 1 }
}
Write-Host "Installing/checking dependencies ..."
& $venvPy -m pip install --disable-pip-version-check -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "Installing dependencies failed (see above)" -ForegroundColor Red; exit 1 }

& $venvPy server.py

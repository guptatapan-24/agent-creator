# Start the Agent Control Center, then open http://127.0.0.1:8000
# Set your key first:   $env:REMAI_API_KEY = "remai_sk_..."
# Or try it offline:     $env:ACC_MOCK = "1"
# If scripts are blocked, run once:  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if (Get-Command py -ErrorAction SilentlyContinue) { $pyExe = "py"; $pyArgs = @("-3") }
else { $pyExe = "python"; $pyArgs = @() }
& $pyExe @pyArgs -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Python 3.10 or newer is required: https://www.python.org/downloads/" -ForegroundColor Red
    exit 1
}

$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "Creating virtual environment in .venv ..."
    & $pyExe @pyArgs -m venv .venv
}
& $venvPy -m pip install --disable-pip-version-check -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit 1 }

if (-not $env:REMAI_API_KEY -and $env:ACC_MOCK -ne "1") {
    Write-Host "WARNING: REMAI_API_KEY is not set. Agents will fail until you set it and restart." -ForegroundColor Yellow
}
Write-Host "Agent Control Center: http://127.0.0.1:8000   (press Ctrl+C to stop)"
& $venvPy server.py

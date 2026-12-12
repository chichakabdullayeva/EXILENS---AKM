<#
.SYNOPSIS
  Start EXILENS locally on http://127.0.0.1:8000 (FastAPI + built React app, SQLite dev database).

.DESCRIPTION
  Creates backend\.venv (Python 3.11 via the py launcher) and installs requirements on first run,
  installs frontend packages with npm ci, builds the frontend, then starts the loopback-only server.
  Nothing is installed globally. Use -Seed to create the synthetic local QA workspaces.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 -Seed
#>
param(
  [int]$Port = 8000,
  [switch]$Seed,
  [switch]$SkipBuild
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
  Write-Host 'Creating Python virtual environment (backend\.venv)...'
  & py -3.11 -m venv (Join-Path $backend '.venv')
  if (-not $?) { throw 'Python 3.11 is required (py -3.11).' }
  & $python -m pip install --upgrade pip
  & $python -m pip install -r (Join-Path $backend 'requirements.txt')
  if (-not $?) { throw 'Installing backend requirements failed.' }
}

if (-not $SkipBuild) {
  Push-Location $frontend
  try {
    if (-not (Test-Path 'node_modules')) { npm ci --no-audit --no-fund; if (-not $?) { throw 'npm ci failed.' } }
    npm run build
    if (-not $?) { throw 'Frontend build failed.' }
  } finally { Pop-Location }
}

if ($Seed) { & $python (Join-Path $backend 'tools\seed_local_qa.py') }

Write-Host "Starting EXILENS on http://127.0.0.1:$Port (Ctrl+C to stop)"
& $python (Join-Path $backend 'tools\run_local.py') --port $Port

<#
.SYNOPSIS
  Run every local verification gate: backend lint (Ruff) and suite (offline SQLite), frontend lint (ESLint),
  typecheck, unit tests, production build and Playwright end-to-end/visual tests (uses the installed Microsoft Edge).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1
  powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1 -SkipE2E
#>
param([switch]$SkipE2E)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$failed = @()

Write-Host '== Backend: lint (Ruff), regression + API suite (offline guard, SQLite) =='
Push-Location $backend
$ruff = Join-Path $backend '.venv\Scripts\ruff.exe'
if (Test-Path $ruff) {
  & $ruff check .; if ($LASTEXITCODE -ne 0) { $failed += 'ruff' }
} else {
  Write-Host 'Ruff is not installed: run .venv\Scripts\python.exe -m pip install -r requirements-dev.txt' -ForegroundColor Yellow
  $failed += 'ruff (not installed)'
}
& $python -I -B tools\offline_pytest.py
if ($LASTEXITCODE -ne 0) { $failed += 'backend' }
Pop-Location

Push-Location $frontend
Write-Host '== Frontend: i18n coverage, lint, typecheck, unit tests, build =='
npm run i18n; node scripts\i18n-keys.mjs | Out-Null
npm run lint -- --max-warnings 0; if ($LASTEXITCODE -ne 0) { $failed += 'eslint' }
npm run typecheck; if ($LASTEXITCODE -ne 0) { $failed += 'typecheck' }
npm test; if ($LASTEXITCODE -ne 0) { $failed += 'vitest' }
npm run build; if ($LASTEXITCODE -ne 0) { $failed += 'build' }
if (-not $SkipE2E) {
  Write-Host '== Frontend: Playwright end-to-end and visual evidence =='
  npx playwright test; if ($LASTEXITCODE -ne 0) { $failed += 'playwright' }
}
Pop-Location

if ($failed.Count) { Write-Host "FAILED: $($failed -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host 'All gates passed.' -ForegroundColor Green

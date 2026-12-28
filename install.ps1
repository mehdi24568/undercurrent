<#
.SYNOPSIS
  Installs Undercurrent locally: Python environment, frontend build, configuration and the synthetic demo dataset.
.EXAMPLE
  .\install.ps1            # full install
  .\install.ps1 -Dev       # also install test and lint tools
  .\install.ps1 -SkipData  # skip dataset generation (run `python -m undercurrent bootstrap` later)
#>
[CmdletBinding()]
param([switch]$Dev, [switch]$SkipFrontend, [switch]$SkipData)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Step([string]$m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Warn([string]$m) { Write-Host "!!  $m" -ForegroundColor Yellow }

# 1. Python >= 3.11
Step "Looking for Python 3.11+"
$candidates = @(@("py", "-3.13"), @("py", "-3.12"), @("py", "-3.11"), @("python3"), @("python"))
$python = $null
foreach ($c in $candidates) {
    $exe = $c[0]; $pre = @($c | Select-Object -Skip 1)
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    try {
        $out = & $exe @pre -c "import sys; print(sys.version_info >= (3, 11))" 2>$null
        if ($LASTEXITCODE -eq 0 -and "$out".Trim() -eq "True") { $python = $c; break }
    } catch { continue }
}
if (-not $python) { throw "Python 3.11 or newer is required. Install it from https://www.python.org/downloads/ and re-run." }
Write-Host "    using: $($python -join ' ')"

# 2. Virtual environment and backend
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Step "Creating virtual environment (.venv)"
    $exe = $python[0]; $pre = @($python | Select-Object -Skip 1)
    & $exe @pre -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
}
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
Step "Installing backend dependencies"
& $venvPy -m pip install --upgrade pip --quiet
$extras = if ($Dev) { "ai,dev" } else { "ai" }
& $venvPy -m pip install --quiet -e "backend[$extras]"
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

# 3. Configuration
if (-not (Test-Path ".env")) {
    Step "Writing .env with a random signing key"
    $bytes = New-Object byte[] 48
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $key = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
    $content = (Get-Content ".env.example" -Raw) -replace "(?m)^UC_SECRET_KEY=.*$", "UC_SECRET_KEY=$key"
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot ".env"), $content, (New-Object Text.UTF8Encoding($false)))
}

# 4. Frontend
if (-not $SkipFrontend) {
    if (Get-Command npm -ErrorAction SilentlyContinue) {
        Step "Building the web interface"
        Push-Location frontend
        try {
            if (Test-Path "package-lock.json") { npm ci --no-audit --no-fund } else { npm install --no-audit --no-fund }
            if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
            npm run build
            if ($LASTEXITCODE -ne 0) { throw "frontend build failed" }
        } finally { Pop-Location }
    } else {
        Warn "Node.js 20+ (npm) not found: the web interface was not built. Install Node.js from https://nodejs.org/ and re-run,"
        Warn "or use Docker (docker compose up --build). The API still works at http://127.0.0.1:8000/docs."
    }
}

# 5. Synthetic dataset, ingestion and model training (about two minutes)
if (-not $SkipData) {
    Step "Generating the synthetic dataset, ingesting it and training models (about two minutes)"
    & $venvPy -W ignore -m undercurrent bootstrap | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "bootstrap failed" }
}

Step "Done. Start Undercurrent with:  .\run.ps1"

<#
.SYNOPSIS
  Starts Undercurrent (API + web interface) on http://127.0.0.1:8000.
#>
[CmdletBinding()]
param([int]$Port = 8000, [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { Write-Host "Not installed yet. Run .\install.ps1 first." -ForegroundColor Yellow; exit 1 }
if (-not (Test-Path "artifacts\panel.pkl")) {
    Write-Host "==> No dataset found: generating it (about two minutes)" -ForegroundColor Cyan
    & $venvPy -W ignore -m undercurrent bootstrap | Out-Null
}
if (-not $NoBrowser) {
    Start-Job -ScriptBlock { param($p) Start-Sleep -Seconds 4; Start-Process "http://127.0.0.1:$p" } -ArgumentList $Port | Out-Null
}
Write-Host "==> Undercurrent on http://127.0.0.1:$Port  (Ctrl+C to stop)" -ForegroundColor Cyan
& $venvPy -m undercurrent serve --port $Port

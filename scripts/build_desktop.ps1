# Build the Undercurrent desktop installer for Windows.
# Requires: the Python environment from install.ps1 (.venv) and Node.js 20+ on PATH.
# Output: desktop\release\Undercurrent-Setup-<version>-x64.exe
param([switch]$SkipSeed, [switch]$SkipBackend)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if ($root.Length -gt 60) {
  # The backend bundle nests files deeply; under a long folder Windows' 260-character path limit breaks DLL loading.
  Write-Warning "Repository path is $($root.Length) characters long. If the bundled backend fails with 'filename or extension is too long', build from a short folder (e.g. C:\src\undercurrent) or map one: subst U: `"$root`"; then run U:\scripts\build_desktop.ps1"
}
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Python environment not found. Run .\install.ps1 first." }

Write-Host "==> 1/5 Frontend build"
Push-Location frontend; npm ci --no-audit --no-fund; npm run build; Pop-Location

Write-Host "==> 2/5 Demo dataset (seed)"
if (-not $SkipSeed) { & $py scripts\build_seed.py; if ($LASTEXITCODE) { throw "seed build failed" } }

Write-Host "==> 3/5 Backend bundle (PyInstaller)"
if (-not $SkipBackend) {
  & $py -m pip install --quiet pyinstaller
  & $py -m PyInstaller desktop\backend\undercurrent-backend.spec --noconfirm --clean --distpath desktop\dist-backend --workpath desktop\build-backend
  if ($LASTEXITCODE) { throw "PyInstaller failed" }
}

Write-Host "==> 4/5 Desktop dependencies and icons"
Push-Location desktop
npm ci --no-audit --no-fund
if (-not (Test-Path node_modules\electron\dist\electron.exe)) { node node_modules\electron\install.js }
node scripts\icons.mjs

Write-Host "==> 5/5 Installer (electron-builder, NSIS)"
# An unset CI secret arrives as an empty string; remove it so that it is not taken for a certificate.
foreach ($v in "CSC_LINK", "CSC_KEY_PASSWORD") { if ((Test-Path "Env:$v") -and -not (Get-Item "Env:$v").Value) { Remove-Item "Env:$v" } }
npx electron-builder --win nsis --x64 --publish never
if ($LASTEXITCODE) { throw "electron-builder failed" }
Pop-Location
Get-ChildItem desktop\release\*.exe | Select-Object Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }

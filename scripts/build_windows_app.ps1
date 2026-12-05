# Windows build: dist\NightExpress\ (the app) and dist\NightExpress-<version>-setup.exe.
# Needs: pip install -e ".[dev]" (PyInstaller), Inno Setup 6 (winget install JRSoftware.InnoSetup).
# Run: powershell -ExecutionPolicy Bypass -File scripts\build_windows_app.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$Py = if ($env:PYTHON) { $env:PYTHON } else { ".venv\Scripts\python.exe" }
$Build = "build\windows"

function Invoke-Checked {
    # @(...): with a single argument after $exe, `$exe, $rest = $args` makes $rest a string,
    # and splatting a string passes its characters one by one.
    $exe = $args[0]
    $rest = @($args | Select-Object -Skip 1)
    & $exe @rest
    if ($LASTEXITCODE -ne 0) { throw "$exe exited with code $LASTEXITCODE" }
}

Write-Host "==> monaco";   Invoke-Checked $Py scripts\fetch_monaco.py
Write-Host "==> xterm.js"; Invoke-Checked $Py scripts\fetch_xterm.py

Write-Host "==> icon"
$env:QT_QPA_PLATFORM = "offscreen"
Invoke-Checked $Py packaging\windows\make_icon.py "$Build\NightExpress.ico"
Remove-Item Env:QT_QPA_PLATFORM

Write-Host "==> pyinstaller"
Invoke-Checked $Py -m PyInstaller --noconfirm --clean --log-level WARN `
    --distpath dist --workpath "$Build\work" packaging\windows\NightExpress.spec

Write-Host "==> installer"
$Version = (& $Py -c "import sys; sys.path.insert(0, 'src'); import nightexpress; print(nightexpress.__version__)").Trim()
# The numbers alone, whatever the rest is (b0, rc1, .dev1): 0.1.0b0 -> 0.1.0.
$Numeric = (& $Py -c "import sys; from packaging.version import Version; print('.'.join(map(str, Version(sys.argv[1]).release)))" $Version).Trim()
$Iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
if (-not $Iscc) {
    $Iscc = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Iscc) { throw "ISCC.exe not found: install Inno Setup 6 (winget install JRSoftware.InnoSetup)" }
Invoke-Checked $Iscc /Q "/DAppVersion=$Version" "/DNumericVersion=$Numeric" packaging\windows\NightExpress.iss

Write-Host "OK: dist\NightExpress\NightExpress.exe, dist\NightExpress-$Version-setup.exe"

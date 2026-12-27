# Builds dist\GestureRemote (app folder) and dist\GestureRemote-windows.zip (to copy to another PC).
# Run from the gesture_remote folder:  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$py = if ($env:VIRTUAL_ENV) { "python" } elseif (Test-Path "$root\..\.venv\Scripts\python.exe") { "$root\..\.venv\Scripts\python.exe" } else { "python" }

Push-Location $root
try {
    & $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\gesture_remote.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
    Copy-Item packaging\Install.cmd, packaging\Uninstall.cmd dist\GestureRemote\
    $zip = "dist\GestureRemote-windows.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    Compress-Archive -Path dist\GestureRemote -DestinationPath $zip
    Write-Host "Built: $root\dist\GestureRemote\GestureRemote.exe"
    Write-Host "Zip for other PCs: $root\$zip"
} finally {
    Pop-Location
}

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

python -X utf8 tools/make_icon.py
if ($LASTEXITCODE -ne 0) { throw "icon generation failed" }

$Build = Join-Path $Root "build"
$Dist = Join-Path $Root "dist"
python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --uac-admin `
    --name LifeAfterSync `
    --icon (Join-Path $Root "assets\app.ico") `
    --add-data "$Root\assets;assets" `
    --distpath $Dist `
    --workpath (Join-Path $Build "pyinstaller") `
    --specpath $Build `
    (Join-Path $Root "run.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

Copy-Item -LiteralPath (Join-Path $Dist "LifeAfterSync.exe") -Destination (Join-Path $Root "LifeAfterSync.exe") -Force
Write-Output ("Built: " + (Join-Path $Root "LifeAfterSync.exe"))

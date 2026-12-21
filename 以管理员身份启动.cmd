@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "SYNC_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$dir = $env:SYNC_DIR; $exe = Join-Path $dir 'LifeAfterSync.exe'; if (Test-Path -LiteralPath $exe) { Start-Process -FilePath $exe -Verb RunAs } else { $run = Join-Path $dir 'run.py'; Start-Process -FilePath 'pythonw' -ArgumentList ('\"' + $run + '\"') -Verb RunAs }"
if errorlevel 1 (
    echo 请求管理员权限失败；你也可以右键“LifeAfterSync.exe”选择“以管理员身份运行”。
    pause
    exit /b 1
)
exit /b 0


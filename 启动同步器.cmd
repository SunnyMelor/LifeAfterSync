@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if exist "%~dp0LifeAfterSync.exe" (
    start "" "%~dp0LifeAfterSync.exe"
    exit /b 0
)
where pythonw >nul 2>nul
if errorlevel 1 (
    echo 未找到 LifeAfterSync.exe，也没有找到 Python 3。
    echo 请把 LifeAfterSync.exe 放在此目录，或安装 Python 3 后重试。
    pause
    exit /b 1
)
start "" pythonw "%~dp0run.py"
exit /b 0


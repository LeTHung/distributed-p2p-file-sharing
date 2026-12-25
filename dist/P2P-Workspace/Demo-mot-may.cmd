@echo off
cd /d "%~dp0"
if exist "P2P-Workspace.exe" (
    start "" "%~dp0P2P-Workspace.exe" --demo
) else if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" studio.py --demo
) else (
    echo Hay giai nen day du thu muc P2P-Workspace hoac cai .venv theo README.
    pause
    exit /b 1
)

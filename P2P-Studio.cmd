@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Can cai Python va tao .venv theo README.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import bencodepy, psycopg, dotenv, PySide6.QtWidgets" 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
start "" ".venv\Scripts\pythonw.exe" studio.py

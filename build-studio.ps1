$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $python -m PyInstaller --noconfirm --onedir --hide-console hide-early --name P2P-Studio --add-data 'database/schema.sql:database' --specpath . --log-level WARN studio.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }

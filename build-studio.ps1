$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$out = Join-Path $PSScriptRoot 'dist'
if (Test-Path (Join-Path $out 'P2P-Workspace')) {
    $out = Join-Path $out (Get-Date -Format 'yyyyMMdd-HHmmss')
}
$schema = Join-Path $PSScriptRoot 'database\schema.sql'
& $python -m PyInstaller --onedir --hide-console hide-early --name P2P-Workspace --add-data "${schema}:database" --specpath build --distpath $out --log-level WARN studio.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
Copy-Item -LiteralPath 'Demo-mot-may.cmd','LAN_DEMO.md' -Destination (Join-Path $out 'P2P-Workspace')
Write-Output (Join-Path $out 'P2P-Workspace\P2P-Workspace.exe')

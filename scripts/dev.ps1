# Starts the backend (127.0.0.1:8765) and the frontend dev server (127.0.0.1:5173).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { Write-Host 'Backend venv missing: see README (Setup).' -ForegroundColor Red; exit 1 }

$backend = Start-Process -PassThru -WorkingDirectory (Join-Path $root 'backend') -FilePath $py `
  -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8765'
$frontend = Start-Process -PassThru -WorkingDirectory (Join-Path $root 'frontend') -FilePath 'npm.cmd' -ArgumentList 'run', 'dev'

Write-Host "Backend  http://127.0.0.1:8765/docs  (pid $($backend.Id))"
Write-Host "App      http://127.0.0.1:5173       (pid $($frontend.Id))"
Write-Host 'Press Enter to stop both.'
[void](Read-Host)
foreach ($p in $backend, $frontend) {
  # kill the whole tree so no orphaned FFmpeg or node keeps running
  & taskkill /PID $p.Id /T /F 2>$null | Out-Null
}

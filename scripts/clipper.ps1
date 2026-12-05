# Reze launcher.
#   clipper.ps1 start   start the backend and the floating companion if needed (never a second one), open the app
#   clipper.ps1 stop    stop backend and companion cleanly (asks first if jobs are active; they resume on next start)
# Desktop shortcuts are created by scripts\install-shortcuts.ps1.
param([ValidateSet('start', 'stop', 'theme')][string]$Action = 'start')

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root 'backend\.venv\Scripts\python.exe'
$PyW = Join-Path $Root 'backend\.venv\Scripts\pythonw.exe'
$Url = 'http://127.0.0.1:8765'
$Logs = Join-Path $Root 'data\logs'
$PidFile = Join-Path $Root 'data\backend.pid'
Add-Type -AssemblyName PresentationFramework
if (-not ('RezeWindowFrame' -as [type])) {
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class RezeWindowFrame {
  private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] private static extern bool EnumWindows(EnumWindowsProc callback, IntPtr lParam);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] private static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
  [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("dwmapi.dll", PreserveSig=true)] private static extern int DwmSetWindowAttribute(IntPtr hWnd, int attribute, ref int value, int size);

  public static IntPtr Find(string title) {
    IntPtr match = IntPtr.Zero;
    EnumWindows((hWnd, lParam) => {
      if (!IsWindowVisible(hWnd)) return true;
      StringBuilder text = new StringBuilder(512);
      GetWindowText(hWnd, text, text.Capacity);
      if (String.Equals(text.ToString(), title, StringComparison.OrdinalIgnoreCase)) {
        match = hWnd;
        return false;
      }
      return true;
    }, IntPtr.Zero);
    return match;
  }

  public static int[] Apply(IntPtr hWnd) {
    int caption = 0x00170B10; // #100b17, COLORREF byte order
    int border = 0x003F2633;  // #33263f
    int text = 0x00F7EAF1;    // #f1eaf7
    int captionResult = DwmSetWindowAttribute(hWnd, 35, ref caption, 4);
    int borderResult = DwmSetWindowAttribute(hWnd, 34, ref border, 4);
    int textResult = DwmSetWindowAttribute(hWnd, 36, ref text, 4);
    return new int[] { captionResult, borderResult, textResult };
  }
}
'@
}

function Show-Message([string]$text, [string]$icon = 'Information', [string]$buttons = 'OK') {
  return [System.Windows.MessageBox]::Show($text, 'Reze', $buttons, $icon)
}

function Get-CompanionProcs {
  @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*app.companion*' })
}

function Start-Companion {
  # Its own lock makes a second copy exit immediately; checking first just avoids a pointless process.
  if ((Get-CompanionProcs).Count -gt 0) { return }
  Start-Process $PyW -ArgumentList '-m', 'app.companion' -WorkingDirectory (Join-Path $Root 'backend')
}

function Test-Backend {
  try { return (Invoke-RestMethod "$Url/api/v1/system/health" -TimeoutSec 2).ok -eq $true } catch { return $false }
}

function Get-PortOwner {
  $c = Get-NetTCPConnection -State Listen -LocalPort 8765 -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($c) { return $c.OwningProcess } else { return $null }
}

function Find-Edge {
  foreach ($p in @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
                   "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe")) {
    if (Test-Path $p) { return $p }
  }
  return $null
}

function Set-RezeWindowTheme {
  $windowsBuild = [int](Get-ItemPropertyValue 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' `
    -Name CurrentBuildNumber -ErrorAction SilentlyContinue)
  if ($windowsBuild -and $windowsBuild -lt 22000) { return $null }
  $deadline = (Get-Date).AddSeconds(8)
  do {
    $handle = [RezeWindowFrame]::Find('Reze')
    if ($handle -ne [IntPtr]::Zero) {
      $result = [RezeWindowFrame]::Apply($handle)
      return [pscustomobject]@{ Handle = $handle; Applied = ($result[0] -eq 0 -and $result[1] -eq 0); HResults = $result }
    }
    Start-Sleep -Milliseconds 250
  } while ((Get-Date) -lt $deadline)
  return $null
}

function Open-KioskWindow {
  $edge = Find-Edge
  if (-not $edge) { Start-Process $Url; return }
  # Older Windows builds cannot color an individual window. A full-screen app removes the OS frame entirely.
  Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" |
    Where-Object { $_.CommandLine -like '*app-window*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  $appProfile = Join-Path $Root 'data\app-window'
  Start-Process $edge -ArgumentList '--kiosk', $Url, '--edge-kiosk-type=fullscreen', "--user-data-dir=`"$appProfile`"", '--no-first-run'
}

function Open-AppWindow {
  $edge = Find-Edge
  if ($edge) {
    # App mode: own window and taskbar entry, no tabs or address bar. Separate profile so it opens as its own window.
    $appProfile = Join-Path $Root 'data\app-window'
    Start-Process $edge -ArgumentList "--app=$Url", "--user-data-dir=`"$appProfile`"", '--start-maximized', '--no-first-run'
    # Edge app windows inherit Windows' orange accent frame. Override colors for Reze only.
    $theme = Set-RezeWindowTheme
    if (-not $theme -or -not $theme.Applied) {
      Open-KioskWindow
    }
  } else {
    Start-Process $Url
  }
}

function Test-UiBuild {
  $frontend = Join-Path $Root 'frontend'
  $dist = Join-Path $frontend 'dist'
  $index = Join-Path $dist 'index.html'
  if (-not (Test-Path $index)) { return $false }
  $html = Get-Content $index -Raw
  $assets = [regex]::Matches($html, '(?:src|href)="(/assets/[^"]+)"')
  if ($assets.Count -eq 0) { return $false }
  foreach ($asset in $assets) {
    $relative = $asset.Groups[1].Value.TrimStart('/').Replace('/', [IO.Path]::DirectorySeparatorChar)
    if (-not (Test-Path (Join-Path $dist $relative))) { return $false }
  }
  return $true
}

function Update-UiBuild {
  # Rebuild the UI only when its source is newer than the last build (needs Node; the old build is kept on failure).
  $dist = Join-Path $Root 'frontend\dist\index.html'
  $frontend = Join-Path $Root 'frontend'
  $srcFiles = @(
    Get-ChildItem -Path (Join-Path $frontend 'src') -Recurse -File
    Get-Item -LiteralPath (Join-Path $frontend 'index.html')
    Get-Item -LiteralPath (Join-Path $frontend 'vite.config.ts')
    Get-Item -LiteralPath (Join-Path $frontend 'tsconfig.json')
    Get-Item -LiteralPath (Join-Path $frontend 'package.json')
  )
  $src = $srcFiles | Sort-Object LastWriteTime -Descending | Select-Object -First 1
  if ((Test-UiBuild) -and $src.LastWriteTime -le (Get-Item $dist).LastWriteTime) { return }
  if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    if (-not (Test-UiBuild)) { throw 'The app UI is missing or incomplete, and Node.js (npm) is not installed.' }
    return
  }
  $p = Start-Process npm.cmd -ArgumentList 'run', 'build' -WorkingDirectory (Join-Path $Root 'frontend') `
        -WindowStyle Hidden -PassThru -Wait -RedirectStandardOutput (Join-Path $Logs 'ui-build.log') `
        -RedirectStandardError (Join-Path $Logs 'ui-build.err.log')
  if ($p.ExitCode -ne 0 -and -not (Test-UiBuild)) { throw "Building the app UI failed. See $Logs\ui-build.err.log" }
  if (-not (Test-UiBuild)) { throw "The built app UI is missing a required asset. See $Logs\ui-build.err.log" }
}

function Start-Clipper {
  New-Item -ItemType Directory -Force $Logs | Out-Null
  if (Test-Backend) {
    $health = Invoke-RestMethod "$Url/api/v1/system/health" -TimeoutSec 3
    if ($health.features.browser_video_upload -ne $true -or $health.features.campaign_brief_and_link_downloads -ne $true -or
        $health.features.campaign_brief_pdf_layout_extraction -ne $true -or $health.features.dashboard_approval_pipeline -ne $true -or
        $health.features.local_operator_chat -ne $true) {
      Show-Message 'Reze needs to restart its backend to load the latest app features. Active jobs can resume from their last completed step.' 'Information' | Out-Null
      Stop-Clipper
      if (Test-Backend) { return } # the user chose not to stop active jobs
    } else {
      try { Update-UiBuild } catch { Show-Message $_.Exception.Message 'Error' | Out-Null; return }
      Start-Companion; Open-AppWindow; return  # already running: never start a second backend
    }
  }

  $owner = Get-PortOwner
  if ($owner) {
    $name = (Get-Process -Id $owner -ErrorAction SilentlyContinue).ProcessName
    Show-Message "Port 8765 is used by another program ($name, pid $owner), so Reze can't start." 'Error' | Out-Null
    exit 1
  }
  if (-not (Test-Path $Py)) { Show-Message "Backend environment missing: $Py`nSee README (Setup)." 'Error' | Out-Null; exit 1 }

  try { Update-UiBuild } catch { Show-Message $_.Exception.Message 'Error' | Out-Null; exit 1 }

  $out = Join-Path $Logs 'server.out.log'
  $err = Join-Path $Logs 'server.err.log'
  $proc = Start-Process $Py -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8765' `
           -WorkingDirectory (Join-Path $Root 'backend') -WindowStyle Hidden -PassThru `
           -RedirectStandardOutput $out -RedirectStandardError $err
  Set-Content -Path $PidFile -Value $proc.Id -Encoding ascii

  $deadline = (Get-Date).AddSeconds(90)
  while ((Get-Date) -lt $deadline) {
    if (Test-Backend) { Start-Companion; Open-AppWindow; return }
    if ($proc.HasExited) { break }
    Start-Sleep -Milliseconds 500
  }
  $tail = if (Test-Path $err) { (Get-Content $err -Tail 12) -join "`n" } else { '(no log)' }
  Show-Message "Reze could not start.`n`n$tail`n`nFull log: $err" 'Error' | Out-Null
  exit 1
}

function Stop-Clipper {
  if (Test-Backend) {
    try {
      $q = (Invoke-RestMethod "$Url/api/v1/system/status" -TimeoutSec 5).queue
      $active = $q.queued + $q.running + $q.waiting
      if ($active -gt 0) {
        $ans = Show-Message "$active job(s) are active. If you stop now they continue from their last finished step next time. Stop anyway?" 'Warning' 'YesNo'
        if ($ans -ne 'Yes') { return }
      }
    } catch { }
  }
  $pids = @()
  if (Test-Path $PidFile) { $pids += [int](Get-Content $PidFile) }
  $owner = Get-PortOwner
  if ($owner) { $pids += $owner }
  foreach ($p in ($pids | Select-Object -Unique)) {
    # Killing the first tree often ends the others already; skip what is gone.
    if (-not (Get-Process -Id $p -ErrorAction SilentlyContinue)) { continue }
    # /T: the whole tree, so no orphaned FFmpeg keeps running
    $null = Start-Process taskkill.exe -ArgumentList '/PID', $p, '/T', '/F' -WindowStyle Hidden -Wait -PassThru
  }
  Remove-Item $PidFile -ErrorAction SilentlyContinue
  Get-CompanionProcs | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  # Close the app window (its own Edge profile), leaving the user's normal browser alone.
  Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" |
    Where-Object { $_.CommandLine -like '*app-window*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
}

if ($Action -eq 'start') { Start-Clipper }
elseif ($Action -eq 'stop') { Stop-Clipper }
else {
  $theme = Set-RezeWindowTheme
  if ($theme -and $theme.Applied) { Write-Host 'Applied Reze dark frame.' }
  else {
    Open-KioskWindow
    Write-Host 'This Windows version cannot recolor the app frame, so Reze opened full-screen without it. Use Alt+F4 to close Reze.'
  }
}

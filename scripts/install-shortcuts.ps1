# Creates "Reze" and "Stop Reze" shortcuts on the desktop (and "Reze" in the Start menu), with an icon built from the
# mascot art slot assets\mascot\{custom,default}\icon.png. Safe to run again: it overwrites only these shortcuts and
# removes the old "Clipper Agent" ones. Run it again after changing icon.png.
Add-Type -AssemblyName System.Drawing
$Root = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $PSScriptRoot 'clipper.ps1'
$Ico = Join-Path $PSScriptRoot 'reze.ico'

$src = @('custom', 'default') | ForEach-Object { Join-Path $Root "assets\mascot\$_\icon.png" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $src) { Write-Host 'No icon.png found: run scripts\make-placeholder-mascot.ps1 first.'; exit 1 }

# Multi-size ICO (16-256 px, PNG entries) so the icon stays crisp in the taskbar, Explorer and Alt+Tab.
$master = [System.Drawing.Image]::FromFile($src)
$pngs = foreach ($s in 16, 24, 32, 48, 64, 128, 256) {
  $bmp = New-Object System.Drawing.Bitmap $s, $s
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.InterpolationMode = 'HighQualityBicubic'; $g.SmoothingMode = 'AntiAlias'; $g.PixelOffsetMode = 'HighQuality'
  $g.DrawImage($master, 0, 0, $s, $s); $g.Dispose()
  $ms = New-Object System.IO.MemoryStream
  $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
  , @($s, $ms.ToArray())
}
$master.Dispose()
$fs = [System.IO.File]::Create($Ico); $w = New-Object System.IO.BinaryWriter $fs
$w.Write([UInt16]0); $w.Write([UInt16]1); $w.Write([UInt16]$pngs.Count)
$offset = 6 + 16 * $pngs.Count
foreach ($p in $pngs) {
  $size = if ($p[0] -ge 256) { 0 } else { $p[0] }
  $w.Write([byte]$size); $w.Write([byte]$size); $w.Write([byte]0); $w.Write([byte]0)
  $w.Write([UInt16]1); $w.Write([UInt16]32); $w.Write([UInt32]$p[1].Length); $w.Write([UInt32]$offset)
  $offset += $p[1].Length
}
foreach ($p in $pngs) { $w.Write($p[1]) }
$w.Close()
Write-Host "Icon: $Ico (from $src)"

$desktop = [Environment]::GetFolderPath('Desktop')
$programs = [Environment]::GetFolderPath('Programs')
foreach ($old in (Join-Path $desktop 'Clipper Agent.lnk'), (Join-Path $desktop 'Stop Clipper Agent.lnk'), (Join-Path $programs 'Clipper Agent.lnk')) {
  if (Test-Path $old) { Remove-Item $old; Write-Host "Removed old $old" }
}

$shell = New-Object -ComObject WScript.Shell
$targets = @(
  @{ Dir = $desktop; Name = 'Reze'; Action = 'start'; Desc = 'Open Reze, your local AI clipping studio' },
  @{ Dir = $desktop; Name = 'Stop Reze'; Action = 'stop'; Desc = 'Stop Reze and its floating companion' },
  @{ Dir = $programs; Name = 'Reze'; Action = 'start'; Desc = 'Open Reze, your local AI clipping studio' }
)
foreach ($t in $targets) {
  $lnk = $shell.CreateShortcut((Join-Path $t.Dir "$($t.Name).lnk"))
  $lnk.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
  $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Launcher`" $($t.Action)"
  $lnk.WorkingDirectory = $Root
  $lnk.IconLocation = if ($t.Action -eq 'stop') { "$env:SystemRoot\System32\shell32.dll,27" } else { "$Ico,0" }
  $lnk.Description = $t.Desc
  $lnk.WindowStyle = 7  # minimized: no console flash
  $lnk.Save()
  Write-Host "Created $(Join-Path $t.Dir "$($t.Name).lnk")"
}

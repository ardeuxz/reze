# Generates the ORIGINAL placeholder mascot set (concept A, "reel sprite") into assets\mascot\default.
# Your own art goes in assets\mascot\custom with the same file names; it overrides these and is never committed.
#   waiting running thinking editing writing done error : 192x192 transparent PNG, one pose per state
#   peek : 192x112, head and paws only (sits on top of the companion card)
#   icon : 256x256 rounded-square app icon, no text
Add-Type -AssemblyName System.Drawing
$Out = Join-Path (Split-Path -Parent $PSScriptRoot) 'assets\mascot\default'
New-Item -ItemType Directory -Force $Out | Out-Null

function ToColor([string]$hex, [int]$alpha = 255) {
  $x = $hex.TrimStart('#')
  if ($x -notmatch '^[0-9a-fA-F]{6}$') { throw "not a #rrggbb colour: [$hex] called from $((Get-PSCallStack)[2].Position.Text)" }
  return [System.Drawing.Color]::FromArgb($alpha, [Convert]::ToInt32($x.Substring(0, 2), 16),
    [Convert]::ToInt32($x.Substring(2, 2), 16), [Convert]::ToInt32($x.Substring(4, 2), 16))
}
function C([string]$hex, [int]$alpha = 255) { return (ToColor $hex $alpha) }
function Brush([string]$hex, [int]$alpha = 255) {
  return [System.Drawing.SolidBrush]::new((ToColor $hex $alpha))
}
function Pen([string]$hex, [double]$width, [int]$alpha = 255) {
  $p = [System.Drawing.Pen]::new((ToColor $hex $alpha), [single]$width)
  $p.StartCap = 'Round'; $p.EndCap = 'Round'; $p.LineJoin = 'Round'; return $p
}
$BODY = '#c3b1f0'; $BELLY = '#ddd2f8'; $INK = '#1d1a24'; $IRIS = '#7fb38a'; $MOUTHCOL = '#5b3f9a'; $CHEEK = '#e9a6d0'
$HALOCOL = '#9b7fd4'; $ACCENT = '#a78bfa'; $GOLD = '#e8c26b'

function New-Canvas($w, $h) {
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.SmoothingMode = 'AntiAlias'; $g.PixelOffsetMode = 'HighQuality'; $g.Clear([System.Drawing.Color]::Transparent)
  return @($bmp, $g)
}

# Draws the sprite with its centre at (cx, cy) and radius r. $eyes: open|happy|up|closed|worried. $mouth: smile|open|flat|wobble
function Draw-Sprite($g, [float]$cx, [float]$cy, [float]$r, [string]$eyes, [string]$mouth, [bool]$halo = $true) {
  if ($halo) {
    $hp = Pen $HALOCOL ($r * 0.09); $hp.DashPattern = @(1.6, 1.2)
    $g.DrawEllipse($hp, $cx - $r * 0.42, $cy - $r * 1.55, $r * 0.84, $r * 0.84)
    $g.FillEllipse((Brush $HALOCOL), $cx - $r * 0.08, $cy - $r * 1.21, $r * 0.16, $r * 0.16)
  }
  $g.FillEllipse((Brush $BODY), $cx - $r, $cy - $r * 0.92, $r * 2, $r * 1.84)
  $g.FillEllipse((Brush $BELLY), $cx - $r * 0.66, $cy + $r * 0.1, $r * 1.32, $r * 0.82)
  $ex = $r * 0.36; $ey = $cy - $r * 0.12; $ew = $r * 0.4; $eh = $r * 0.48
  foreach ($s in -1, 1) {
    $x = $cx + $s * $ex
    switch ($eyes) {
      'happy'   { $g.DrawArc((Pen $INK ($r * 0.09)), $x - $ew / 2, $ey - $eh * 0.1, $ew, $eh * 0.6, 200, 140) }
      'closed'  { $g.DrawArc((Pen $INK ($r * 0.08)), $x - $ew / 2, $ey - $eh * 0.35, $ew, $eh * 0.6, 20, 140) }
      default {
        $h = if ($eyes -eq 'worried') { $eh * 0.8 } else { $eh }
        $g.FillEllipse((Brush $INK), $x - $ew / 2, $ey - $h / 2, $ew, $h)
        $dx = if ($eyes -eq 'up') { -$ew * 0.12 } else { 0 }; $dy = if ($eyes -eq 'up') { -$h * 0.16 } else { $h * 0.06 }
        $ir = $ew * 0.6
        $g.FillEllipse((Brush $IRIS), $x - $ir / 2 + $dx, $ey - $ir / 2 + $dy, $ir, $ir)
        $hl = $ew * 0.26
        $g.FillEllipse((Brush '#ffffff'), $x + $ew * 0.05 + $dx, $ey - $h * 0.3 + $dy, $hl, $hl)
        if ($eyes -eq 'worried') {
          $g.DrawLine((Pen $INK ($r * 0.06)), $x - $s * $ew * 0.5, $ey - $h * 0.85, $x + $s * $ew * 0.3, $ey - $h * 0.65)
        }
      }
    }
    $g.FillEllipse((Brush $CHEEK 170), $x + $s * $r * 0.24 - $r * 0.14, $ey + $eh * 0.55, $r * 0.28, $r * 0.16)
  }
  $my = $cy + $r * 0.36
  switch ($mouth) {
    'open'   { $g.FillPie((Brush $MOUTHCOL), $cx - $r * 0.16, $my - $r * 0.14, $r * 0.32, $r * 0.3, 0, 180) }
    'flat'   { $g.DrawLine((Pen $MOUTHCOL ($r * 0.07)), $cx - $r * 0.1, $my, $cx + $r * 0.1, $my) }
    'wobble' { $g.DrawBezier((Pen $MOUTHCOL ($r * 0.07)), $cx - $r * 0.14, $my, $cx - $r * 0.05, $my - $r * 0.07, $cx + $r * 0.05, $my + $r * 0.07, $cx + $r * 0.14, $my) }
    default  { $g.DrawArc((Pen $MOUTHCOL ($r * 0.08)), $cx - $r * 0.16, $my - $r * 0.14, $r * 0.32, $r * 0.24, 20, 140)
               $g.DrawLine((Pen $MOUTHCOL ($r * 0.08)), $cx + $r * 0.14, $my - $r * 0.03, $cx + $r * 0.21, $my - $r * 0.09) }  # sly corner
  }
}

function Save($bmp, $g, $name) { $g.Dispose(); $bmp.Save((Join-Path $Out "$name.png"), [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose(); Write-Host "  $name.png" }

$poses = @{
  waiting  = @{ eyes = 'happy';   mouth = 'smile' }
  running  = @{ eyes = 'open';    mouth = 'flat' }
  thinking = @{ eyes = 'up';      mouth = 'wobble' }
  editing  = @{ eyes = 'open';    mouth = 'smile' }
  writing  = @{ eyes = 'closed';  mouth = 'smile' }
  done     = @{ eyes = 'happy';   mouth = 'open' }
  error    = @{ eyes = 'worried'; mouth = 'wobble' }
  importing = @{ eyes = 'open';   mouth = 'smile' }
  rendering = @{ eyes = 'open';   mouth = 'flat' }
  paused    = @{ eyes = 'closed'; mouth = 'flat' }
}
foreach ($k in $poses.Keys) {
  $c = New-Canvas 192 192; $bmp = $c[0]; $g = $c[1]
  Draw-Sprite $g 96 112 62 $poses[$k].eyes $poses[$k].mouth
  switch ($k) {
    'waiting'  { $g.FillEllipse((Brush $CHEEK), 22, 40, 12, 12); $g.FillEllipse((Brush $CHEEK), 32, 40, 12, 12)
                 $g.FillPolygon((Brush $CHEEK), [System.Drawing.PointF[]]@((New-Object System.Drawing.PointF 22.5, 48), (New-Object System.Drawing.PointF 43.5, 48), (New-Object System.Drawing.PointF 33, 60))) }
    'running'  { foreach ($i in 0..2) { $g.DrawLine((Pen $ACCENT 5), 166, (88 + $i * 16), 182, (82 + $i * 16)) } }
    'thinking' { $f = New-Object System.Drawing.Font 'Segoe UI', 40, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
                 $g.DrawString('?', $f, (Brush $ACCENT), 146, 22) }
    'editing'  { $p = Pen $ACCENT 5; $g.DrawEllipse($p, 150, 30, 14, 14); $g.DrawEllipse($p, 168, 40, 14, 14)
                 $g.DrawLine($p, 162, 42, 184, 22); $g.DrawLine($p, 168, 46, 186, 34) }
    'writing'  { $p = Pen $ACCENT 6; $g.DrawLine($p, 150, 60, 178, 32); $g.FillEllipse((Brush $ACCENT), 145, 58, 9, 9)
                 $g.DrawBezier((Pen $ACCENT 3), 120, 176, 135, 168, 150, 184, 168, 172) }
    'done'     { foreach ($a in @(@(24, 50, 12, 34), @(40, 40, 36, 20), @(168, 50, 180, 34), @(152, 40, 156, 20))) {
                   $g.DrawLine((Pen $GOLD 6), $a[0], $a[1], $a[2], $a[3]) } }
    'importing' { $p = Pen '#3fb6a8' 5; $g.DrawLine($p, 168, 22, 168, 52); $g.DrawLine($p, 156, 42, 168, 54); $g.DrawLine($p, 180, 42, 168, 54)
                  $g.DrawLine($p, 150, 62, 186, 62) }
    'rendering' { $g.FillPolygon((Brush '#e2b341'), [System.Drawing.PointF[]]@((New-Object System.Drawing.PointF 156, 26), (New-Object System.Drawing.PointF 156, 58), (New-Object System.Drawing.PointF 182, 42))) }
    'paused'    { $f = New-Object System.Drawing.Font 'Segoe UI', 22, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
                  $g.DrawString('z', $f, (Brush '#8b8794'), 150, 40); $g.DrawString('z', $f, (Brush '#8b8794'), 166, 20) }
    'error'    { $g.FillEllipse((Brush '#8ec5e8'), 150, 56, 14, 18)
                 $g.FillPolygon((Brush '#8ec5e8'), [System.Drawing.PointF[]]@((New-Object System.Drawing.PointF 151, 63), (New-Object System.Drawing.PointF 163, 63), (New-Object System.Drawing.PointF 157, 48))) }
  }
  Save $bmp $g $k
}

# peek: head over a card edge with two paws
$c = New-Canvas 192 112; $bmp = $c[0]; $g = $c[1]
Draw-Sprite $g 96 84 58 'open' 'smile' $false
$g.FillRectangle([System.Drawing.Brushes]::Transparent, 0, 100, 192, 12)
foreach ($px in 56, 136) { $g.FillEllipse((Brush $BODY), $px - 16, 92, 32, 20); $g.DrawArc((Pen '#a891dc' 2.5), $px - 8, 98, 8, 8, 180, 180); $g.DrawArc((Pen '#a891dc' 2.5), $px, 98, 8, 8, 180, 180) }
Save $bmp $g 'peek'

# icon: rounded lavender tile with the sprite's face, readable at 16 px (big eyes, no halo detail)
$c = New-Canvas 256 256; $bmp = $c[0]; $g = $c[1]
$rect = New-Object System.Drawing.Rectangle 6, 6, 244, 244; $rr = 56
$gp = New-Object System.Drawing.Drawing2D.GraphicsPath
$gp.AddArc($rect.X, $rect.Y, $rr, $rr, 180, 90); $gp.AddArc($rect.Right - $rr, $rect.Y, $rr, $rr, 270, 90)
$gp.AddArc($rect.Right - $rr, $rect.Bottom - $rr, $rr, $rr, 0, 90); $gp.AddArc($rect.X, $rect.Bottom - $rr, $rr, $rr, 90, 90); $gp.CloseFigure()
$lg = New-Object System.Drawing.Drawing2D.LinearGradientBrush $rect, (C '#8b6fe0'), (C '#5b3fa8'), 60
$g.FillPath($lg, $gp)
Draw-Sprite $g 128 146 84 'open' 'smile' $false
Save $bmp $g 'icon'
Write-Host "Placeholder mascot written to $Out"

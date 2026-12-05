"""External tool discovery and validation. FFmpeg is required with libx264, libass and loudnorm; NVENC is optional."""
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class FfmpegInfo:
    path: str
    ok: bool
    version: str | None = None
    libx264: bool = False
    libass: bool = False
    loudnorm: bool = False
    nvenc: bool = False
    problems: list[str] = field(default_factory=list)


def _out(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30, creationflags=NO_WINDOW)
    return (r.stdout or "") + (r.stderr or "")


def check_ffmpeg(ffmpeg: Path, ffprobe: Path) -> FfmpegInfo:
    info = FfmpegInfo(path=str(ffmpeg), ok=False)
    for p in (ffmpeg, ffprobe):
        if not Path(p).is_file():
            info.problems.append(f"not found: {p}")
    if info.problems:
        return info
    ver = _out([str(ffmpeg), "-hide_banner", "-version"])
    enc = _out([str(ffmpeg), "-hide_banner", "-encoders"])
    flt = _out([str(ffmpeg), "-hide_banner", "-filters"])
    info.version = ver.splitlines()[0] if ver else None
    info.libx264 = "libx264" in ver
    info.libass = "libass" in ver
    info.loudnorm = " loudnorm " in flt
    info.nvenc = "h264_nvenc" in enc
    for name, have in (("libx264", info.libx264), ("libass", info.libass), ("loudnorm", info.loudnorm)):
        if not have:
            info.problems.append(f"FFmpeg build lacks {name}")
    info.ok = not info.problems
    return info

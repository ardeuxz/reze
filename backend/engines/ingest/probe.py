"""Read-only inspection of a source file: SHA-256 and ffprobe. Never writes to the source."""
import hashlib
import json
import subprocess
from pathlib import Path

from app.schemas.media import SourceSpec

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sha256_file(path: Path, chunk: int = 4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:  # read-only
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def _fps(rate: str | None) -> float | None:
    if not rate or rate == "0/0":
        return None
    num, _, den = rate.partition("/")
    try:
        return round(float(num) / float(den or 1), 3)
    except (ValueError, ZeroDivisionError):
        return None


def ffprobe(ffprobe_path: Path, path: Path) -> dict:
    r = subprocess.run(
        [str(ffprobe_path), "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True, text=True, errors="replace", timeout=120, creationflags=NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {(r.stderr or '').strip()[:400]}")
    return json.loads(r.stdout)


def _rotation(stream: dict) -> int:
    """Clockwise display rotation in degrees (0, 90, 180, 270) from side data (FFmpeg 5+) or the old rotate tag."""
    for sd in stream.get("side_data_list") or []:
        if "rotation" in sd:
            return round(float(sd["rotation"])) % 360
    try:
        return round(float((stream.get("tags") or {}).get("rotate", 0))) % 360
    except ValueError:
        return 0


def spec_from_probe(probe: dict, sha256: str, size_bytes: int) -> SourceSpec:
    streams = probe.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float(probe.get("format", {}).get("duration") or (v or {}).get("duration") or 0)
    width, height = (v.get("width"), v.get("height")) if v else (None, None)
    # Phones store vertical video as landscape + a rotation flag; FFmpeg auto-rotates, so report displayed size.
    if v and _rotation(v) % 180 == 90:
        width, height = height, width
    return SourceSpec(
        sha256=sha256, size_bytes=size_bytes, duration_s=round(dur, 3), width=width, height=height,
        fps=_fps(v.get("avg_frame_rate") or v.get("r_frame_rate")) if v else None,
        has_audio=a is not None,
        video_codec=v.get("codec_name") if v else None, audio_codec=a.get("codec_name") if a else None)

"""Fixed FFmpeg command builders. Inputs are typed values, never free text from an AI.

Each builder returns an argument list (no shell). Outputs are always new files; the source is only ever an input.
"""
from pathlib import Path


def extract_audio(ffmpeg: Path, src: Path, out_wav: Path) -> list[str]:
    """16 kHz mono 16-bit WAV for Whisper (decision 0001: our FFmpeg decodes, not PyAV)."""
    return [str(ffmpeg), "-hide_banner", "-nostdin", "-y", "-i", str(src),
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out_wav)]


LOGO_TOP, LOGO_MARGIN = 0.06, 0.04  # below the TikTok/Reels top tabs, in from the side edge


def render_clip(ffmpeg: Path, src: Path, out_mp4: Path, start_s: float, end_s: float, crop: tuple[int, int, int, int],
                kind: str, nvenc: bool, loudness_lufs: float, ass_name: str | None, fit: bool = False,
                logo: dict | None = None, logo_path: Path | None = None, background: str = "blur") -> list[str]:
    """Cut, crop to 9:16 (or fit the whole frame on a blurred fill), scale, burn ASS captions, normalise loudness.
    Run with cwd = the folder holding the .ass, so the filter gets a bare file name (Windows drive colons break
    FFmpeg filter syntax)."""
    w, h, x, y = crop
    out_w, out_h = (1080, 1920) if kind == "final" else (720, 1280)
    fg = f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
    if fit and background in ("black", "white"):  # the clipper "post" look: the frame on a flat colour
        vf = f"{fg},pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:color={background},setsar=1"
    elif fit:
        vf = (f"split=2[bg][fg];[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},"
              f"boxblur=24:2,eq=brightness=-0.12[b];[fg]{fg}[f];"
              f"[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1")
    else:
        vf = f"crop={w}:{h}:{x}:{y},scale={out_w}:{out_h}:flags=lanczos,setsar=1"
    logo_in: list[str] = []
    if logo and logo_path:  # campaign logo in a top corner, under the captions (LOGO_TOP/LOGO_MARGIN of the frame)
        lw = round(out_w * logo["width"] / 2) * 2
        mx, my = round(out_w * LOGO_MARGIN), round(out_h * logo.get("at", LOGO_TOP))
        x = "(W-w)/2" if "at" in logo else mx if logo["corner"] == "top-left" else f"W-w-{mx}"  # at: under a kept frame
        vf = (f"[0:v]{vf}[base];[1:v]scale={lw}:-2:flags=lanczos,format=rgba,"
              f"colorchannelmixer=aa={logo['opacity']:.2f}[logo];[base][logo]overlay={x}:{my}:shortest=1")
        logo_in = ["-loop", "1", "-i", str(logo_path)]
    if ass_name:
        vf += f",ass={ass_name}:original_size=1080x1920"
    if kind == "draft" and nvenc:
        venc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "26", "-b:v", "0"]
    elif kind == "draft":
        venc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24"]
    else:
        venc = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high"]
    return [str(ffmpeg), "-hide_banner", "-nostdin", "-y", "-ss", f"{start_s:.3f}", "-to", f"{end_s:.3f}",
            "-i", str(src), *logo_in,
            *(["-filter_complex", vf + "[v]", "-map", "[v]", "-map", "0:a?"] if logo_in else ["-vf", vf]),
            *venc, "-pix_fmt", "yuv420p",
            "-af", f"loudnorm=I={loudness_lufs}:TP=-1.5:LRA=11", "-ar", "48000",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_mp4)]


def measure_loudness(ffmpeg: Path, media: Path) -> list[str]:
    return [str(ffmpeg), "-hide_banner", "-nostdin", "-i", str(media), "-vn", "-af", "ebur128=peak=true",
            "-f", "null", "-"]


def proxy(ffmpeg: Path, src: Path, out_mp4: Path, height: int, nvenc: bool) -> list[str]:
    """Low-resolution browser-playable preview. NVENC when available (decision 0001), else x264 veryfast."""
    scale = f"scale=-2:'min({height},ih)'"
    venc = (["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "28", "-b:v", "0"] if nvenc
            else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28"])
    return [str(ffmpeg), "-hide_banner", "-nostdin", "-y", "-i", str(src), "-vf", scale, *venc,
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out_mp4)]

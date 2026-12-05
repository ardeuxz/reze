"""ASS captions from word timings (draft and FFmpeg final renderer; decision 0001).

Style from docs/editing-style-research.md: 1-3 words at a time, bold uppercase with a heavy outline, placed
mid-lower, current word highlighted. Times are relative to the clip start.
"""
import re

from app.schemas.clips import Captions, Hook
from app.schemas.media import Word
from engines.intelligence.moments import SWEARS

W, H = 1080, 1920
GAP_BREAK_S = 0.6  # a pause this long starts a new caption line


def ass_color(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def ts(sec: float) -> str:
    sec = max(0.0, sec)
    cs = round(sec * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _clean(text: str, upper: bool) -> str:
    # Braces/backslashes would become ASS tags; a line break would end the event line early.
    t = " ".join(text.split()).replace("{", "(").replace("}", ")").replace("\\", "/")
    # On-screen swearing limits reach and breaks brand-safe campaigns: mask the vowels (the audio is untouched).
    t = SWEARS.sub(lambda m: m.group(0)[0] + re.sub(r"[aeiou]", "*", m.group(0)[1:], flags=re.I), t)
    return t.upper() if upper else t


def chunk_words(words: list[Word], per_line: int) -> list[list[Word]]:
    chunks: list[list[Word]] = []
    for w in words:
        cur = chunks[-1] if chunks else None
        if (cur is None or len(cur) >= per_line or w.s - cur[-1].e > GAP_BREAK_S
                or re.search(r"[.?!]$", cur[-1].w.strip())):
            chunks.append([w])
        else:
            cur.append(w)
    return chunks


def build_ass(words: list[Word], clip_start: float, clip_end: float, cap: Captions, hook: Hook,
              hook_text: str | None, caption_y: float | None = None, hook_top: float = 0.12,
              hook_bottom: float | None = None, ink: str | None = None) -> str:
    """words: transcript words overlapping the clip (absolute times). caption_y/hook_top: placement chosen to avoid
    burned-in text (fractions of height); default to the style's own position. hook_bottom: the title's last line
    ends there (just above a kept frame). ink: flat text colour on a solid background, no outline or shadow."""
    fg = ass_color(ink) if ink else "&H00FFFFFF"
    flat = ink is not None
    inside = [w for w in words if w.e > clip_start and w.s < clip_end and w.w.strip()]
    y = round(H * (caption_y if caption_y is not None else cap.y))
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Cap,{cap.font},{cap.size},{fg},{fg},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,"
        f"{3 if cap.style == 'background' and not flat else 1},"
        f"{0 if cap.style == 'background' or flat else 4 if cap.style == 'outlined' or cap.size < 72 else 7},"
        f"{0 if flat else 2},5,60,60,0,1",
        f"Style: Hook,{cap.font},72,&H00FFFFFF,&H00FFFFFF,&H00000000,&H28000000,-1,0,0,0,100,100,0,0,3,18,0,8,"
        f"90,90,{round(H * hook_top)},1",
        f"Style: Title,{cap.font},{54 if flat else 62},{fg},{fg},&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,"
        f"{0 if flat else 4},{0 if flat else 2},8,80,80,{round(H * hook_top)},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if hook.enabled and hook_text:
        title = hook.style == "title"
        end = clip_end - clip_start if title else min(hook.seconds, clip_end - clip_start)
        at = f"{{\\an2\\pos({W // 2},{round(H * hook_bottom)})}}" if title and hook_bottom else ""
        lines.append(f"Dialogue: 1,{ts(0)},{ts(end)},{'Title' if title else 'Hook'},,0,0,0,,"
                     f"{at}{_clean(hook_text, False)}")
    if cap.enabled:
        hl = ass_color(cap.highlight)
        pos = f"{{\\an5\\pos({W // 2},{y})}}"
        for chunk in chunk_words(inside, cap.words_per_line):
            texts = [_clean(w.w, cap.uppercase) for w in chunk]
            end_chunk = chunk[-1].e
            if cap.style == "clean":
                lines.append(f"Dialogue: 0,{ts(chunk[0].s - clip_start)},{ts(end_chunk - clip_start)},Cap,,0,0,0,,"
                             f"{pos}{' '.join(texts)}")
                continue
            for i, w in enumerate(chunk):  # one event per word: the spoken word is highlighted
                start = w.s if i else chunk[0].s
                end = chunk[i + 1].s if i + 1 < len(chunk) else end_chunk
                body = " ".join(f"{{\\c{hl}}}{t}{{\\c{fg}}}" if j == i else t for j, t in enumerate(texts))
                lines.append(f"Dialogue: 0,{ts(start - clip_start)},{ts(max(end, start + 0.05) - clip_start)},"
                             f"Cap,,0,0,0,,{pos}{body}")
    return "\n".join(lines) + "\n"

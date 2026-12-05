"""Read text from a screenshot (campaign brief images) with Windows' built-in OCR. Local and free.

Two passes over prepared copies of the image (2x grey and 3x black-and-white, dark-on-light): each catches bold or
light words the other misses, so the lines are merged word by word. The result is data for the brief analyser and
the owner reviews the extracted rules before saving them.
shortcut: Windows-only (Windows.Media.Ocr); add a cross-platform engine if Reze ever runs elsewhere.
"""
import difflib
import re
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from app.core.tools import NO_WINDOW

SCRIPT = Path(__file__).with_name("ocr.ps1")
MAX_PIXELS = 40_000_000  # guards the 3x upscale on huge screenshots
_ICON = re.compile(r"^(?:[O0@®©o]|\W)\s+(?=\S)")  # checkbox/tick icons read as a stray first character


def _variants(data: bytes, folder: Path) -> list[Path]:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError("Reze could not open this image. Use PNG or JPG.")
    if img.mean() < 128:  # dark theme screenshots: OCR reads dark text on light best
        img = 255 - img
    out = []
    for name, scale, binary in (("a.png", 2, False), ("b.png", 3, True)):
        if img.shape[0] * img.shape[1] * scale * scale > MAX_PIXELS:
            scale = max(1, int((MAX_PIXELS / (img.shape[0] * img.shape[1])) ** 0.5))
        v = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        if binary:
            _, v = cv2.threshold(v, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        cv2.imwrite(str(folder / name), v)
        out.append(folder / name)
    return out


def _ocr(path: Path) -> list[str]:
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                        str(SCRIPT), str(path)], capture_output=True, timeout=90, creationflags=NO_WINDOW)
    if r.returncode != 0:
        msg = r.stderr.decode("utf-8", "replace")
        if "no OCR language" in msg:
            raise ValueError("Windows has no OCR language installed. Add English in Settings > Time & language.")
        raise ValueError("Windows OCR could not read this image.")
    return [_ICON.sub("", line).strip() for line in r.stdout.decode("utf-8", "replace").splitlines() if line.strip()]


def merge_lines(a: list[str], b: list[str]) -> list[str]:
    """Line-up the two passes; inside matching lines keep pass A's spelling and add words only pass B found."""
    out = []
    pairs = {}
    for i, line in enumerate(a):  # match each A line to its most similar B line
        best = max(range(len(b)), key=lambda j: difflib.SequenceMatcher(None, line, b[j]).ratio(), default=None)
        if best is not None and difflib.SequenceMatcher(None, line, b[best]).ratio() >= 0.6:
            pairs[i] = best
    for i, line in enumerate(a):
        if i not in pairs:
            out.append(line)
            continue
        wa, wb = line.split(), b[pairs[i]].split()
        merged = []
        for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, wa, wb, autojunk=False).get_opcodes():
            merged.extend(wa[a1:a2] if op != "insert" else wb[b1:b2])
        out.append(" ".join(merged))
    return out


def image_text(data: bytes) -> str:
    with tempfile.TemporaryDirectory(prefix="reze-ocr-") as tmp:
        first, second = (_ocr(p) for p in _variants(data, Path(tmp)))
    lines: list[str] = []
    for line in merge_lines(first, second):  # re-join sentences the screenshot wrapped onto a second line
        if lines and not re.search(r"[.!?:)\"]$", lines[-1]) and line[:1].islower():
            lines[-1] += " " + line
        else:
            lines.append(line)
    return "\n".join(lines)

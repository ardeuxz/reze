"""Low-memory visual-only moments for confirmed gaming trailers without speech."""
from dataclasses import dataclass
from math import exp
from pathlib import Path
from typing import Callable

VISUAL_FINDER_VERSION = 3


@dataclass(frozen=True)
class VisualMoment:
    start_s: float
    end_s: float
    score: float
    scene_change_rate: float
    frame_activity: float


def rank_activity_windows(samples: list[tuple[float, float]], duration_s: float,
                          min_s: float = 10.0, max_s: float = 15.0,
                          stride_s: float = 2.5, limit: int = 3) -> list[VisualMoment]:
    """Rank fixed, reviewable windows from sparse (timestamp, frame-difference) samples.

    Scores reward active motion and shot changes. They do not claim semantic understanding or virality.
    """
    if duration_s < min_s or len(samples) < 4:
        return []
    window_s = min(max_s, max(min_s, 12.5))
    starts = [i * stride_s for i in range(int(max(0, duration_s - window_s) / stride_s) + 1)]
    tail = max(0.0, duration_s - window_s)
    if not starts or tail - starts[-1] > stride_s * 0.45:
        starts.append(tail)
    candidates: list[VisualMoment] = []
    for start in starts:
        end = min(duration_s, start + window_s)
        values = [v for t, v in samples if start <= t < end]
        if len(values) < 3:
            continue
        activity = sum(values) / len(values)
        cuts = sum(v >= 35.0 for v in values) / len(values)
        score = 100.0 * (0.55 * (1.0 - exp(-cuts))
                         + 0.45 * (1.0 - exp(-activity / 45.0)))
        candidates.append(VisualMoment(round(start, 2), round(end, 2), round(score, 1),
                                       round(cuts, 3), round(activity, 2)))
    selected: list[VisualMoment] = []
    for item in sorted(candidates, key=lambda x: (-x.score, x.start_s)):
        if any(min(item.end_s, old.end_s) - max(item.start_s, old.start_s) > 0 for old in selected):
            continue
        selected.append(item)
        if len(selected) >= limit:
            break
    return sorted(selected, key=lambda x: -x.score)


def analyze_visual_trailer(path: Path, duration_s: float, min_s: float = 10.0,
                           max_s: float = 15.0,
                           progress_cb: Callable[[float], None] | None = None) -> list[VisualMoment]:
    """Sample a 160×90 grayscale frame twice per second; no extra ML model or persistent worker."""
    import cv2

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return []
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    frame_step = max(1, round(fps / 2.0))
    samples: list[tuple[float, float]] = []
    previous = None
    index = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if index % frame_step == 0:
                small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                change = float(cv2.absdiff(gray, previous).mean()) if previous is not None else 0.0
                samples.append((index / fps, change))
                previous = gray
            index += 1
            if progress_cb and index % max(1, round(fps * 10)) == 0 and total_frames:
                progress_cb(min(0.99, index / total_frames))
    finally:
        cap.release()
    if progress_cb:
        progress_cb(1.0)
    return rank_activity_windows(samples, duration_s, min_s=min_s, max_s=max_s)

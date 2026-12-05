"""Find text already burned into the footage (captions, titles) so Reze's captions don't land on it.

No OCR: caption lines are wide, short bands of dense sharp edges that stay at the same height across frames.
Edges -> joined horizontally -> line-shaped boxes -> per-height occupancy over the sampled frames.
shortcut: edge heuristic, not OCR; busy textures (signs, foliage) can trip it. Upgrade to RapidOCR if it misfires.
"""
import numpy as np

BINS = 48                 # height profile resolution (each bin ~2% of the frame)
OCCUPIED = 0.25           # a band is taken when text shows there in at least this share of sampled frames


CAPTION_HALF = 0.045     # half-height of one caption line (84 px font at 1920)
CAPTION_CANDIDATES = [0.72, 0.80, 0.52, 0.42, 0.32]
HOOK_HEIGHT = 0.14       # the boxed hook title wraps to up to 3 lines below its top edge
HOOK_TOPS = [0.05, 0.22, 0.30, 0.38, 0.46]
CLEARANCE = 0.02         # gap kept to burned-in text: boxes grow by a line now and then, and touching boxes read as one


def sample_profile(video, start_s: float, end_s: float, crop: tuple[int, int, int, int], face_model=None,
                   per_s: float = 1.0, check_cancel=lambda: None) -> dict:
    """Text and face occupancy of the area that will be rendered (the 9:16 crop window), ~1 frame per second.
    face_model: path to the MediaPipe face detector, or None to skip faces."""
    import cv2
    cw, ch, x, y = crop
    cap = cv2.VideoCapture(str(video))  # read-only
    grays, faces = [], np.zeros(BINS)
    det = _face_detector(face_model) if face_model else None
    try:
        t = start_s
        while t < end_s:
            check_cancel()
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, f = cap.read()
            if not ok:
                break
            small = cv2.resize(f[y:y + ch, x:x + cw], (360, 640))  # fixed size: thresholds are tuned for it
            grays.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
            if det:
                faces += _face_rows(det, small)
            t += 1 / per_s
    finally:
        cap.release()
        if det:
            det.close()
    n = len(grays) or 1
    return {"text": occupancy(grays), "faces": [round(float(v), 3) for v in faces / n]}


def _face_detector(model):
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision
    return vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(model)), running_mode=vision.RunningMode.IMAGE,
        min_detection_confidence=0.5))


def _face_rows(det, bgr: np.ndarray) -> np.ndarray:
    """Bands covered by a face in one frame, padded to include hair and chin."""
    import cv2
    import mediapipe as mp
    seen = np.zeros(BINS)
    img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    for d in det.detect(img).detections:
        b, h = d.bounding_box, bgr.shape[0]
        top, bottom = (b.origin_y - 0.3 * b.height) / h, (b.origin_y + 1.2 * b.height) / h
        seen[max(0, int(top * BINS)):min(BINS, int(np.ceil(bottom * BINS)))] = 1
    return seen


def _both(text: list[float] | None, faces: list[float] | None) -> list[float] | None:
    if not text and not faces:
        return None
    return [max(a, b) for a, b in zip(text or [0.0] * BINS, faces or [0.0] * BINS)]


def place(text: list[float] | None, caption_y: float, hook_top: float, faces: list[float] | None = None) -> dict:
    """Caption centre and hook top. Text in the footage must be avoided; faces are avoided when a spot clear of both
    exists, otherwise the text-free spot is used and *_on_face says so."""
    def pick(preferred, candidates, half):
        half += CLEARANCE
        y, ok = choose_y(_both(text, faces), preferred, candidates, half)
        if ok:
            return y, True, False
        # No spot clear of both: among text-free spots, cover as little face as possible (a talking head: the top
        # edge over hair beats the forehead), then stay close to the preferred height.
        free = [c for c in sorted({preferred, *candidates}) if band_busy(text, c, half) < OCCUPIED] if text else \
            sorted({preferred, *candidates})
        if not free:
            return preferred, False, bool(faces) and band_busy(faces, preferred, half) >= OCCUPIED
        y = min(free, key=lambda c: (round(band_mean(faces, c, half), 2), abs(c - preferred)))
        return y, True, bool(faces) and band_busy(faces, y, half) >= OCCUPIED

    cy, cap_ok, cap_face = pick(caption_y, CAPTION_CANDIDATES, CAPTION_HALF)
    mid, hook_ok, hook_face = pick(hook_top + HOOK_HEIGHT / 2, [t + HOOK_HEIGHT / 2 for t in HOOK_TOPS],
                                   HOOK_HEIGHT / 2)
    return {"caption_y": round(cy, 3), "caption_free": cap_ok, "caption_on_face": cap_face,
            "hook_top": round(mid - HOOK_HEIGHT / 2, 3), "hook_free": hook_ok, "hook_on_face": hook_face}


def text_boxes(gray: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Line-shaped text candidates (x, y, w, h) in one grayscale frame."""
    import cv2
    h, w = gray.shape
    edges = cv2.Canny(gray, 100, 220)
    joined = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, w // 40), 3)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    boxes = []
    for i in range(1, n):
        x, y, bw, bh, _ = stats[i]
        line = 0.018 * h <= bh <= 0.11 * h and bw >= 0.2 * w and bw >= 2.5 * bh
        # Boxed multi-line captions merge into one block (measured: 0.21 of height, ~2:1, edge density 0.09; a shirt
        # nearby was 1.3:1 at 0.02), so accept wide, dense blocks too.
        block = 0.11 * h < bh <= 0.25 * h and bw >= 0.5 * w and bw >= 1.6 * bh
        if not (line or block):
            continue
        density = edges[y:y + bh, x:x + bw].mean() / 255
        if density >= (0.08 if line else 0.07):  # letters are dense in edges; a horizon or table edge is not
            boxes.append((int(x), int(y), int(bw), int(bh)))
    return boxes


def occupancy(frames: list[np.ndarray]) -> list[float]:
    """Share of frames with text in each of BINS horizontal bands (0 = top)."""
    if not frames:
        return [0.0] * BINS
    hits = np.zeros(BINS)
    for g in frames:
        seen = np.zeros(BINS, dtype=bool)
        for _, y, _, bh in text_boxes(g):
            seen[int(y / g.shape[0] * BINS):int(np.ceil((y + bh) / g.shape[0] * BINS))] = True
        hits += seen
    return [round(float(v), 3) for v in hits / len(frames)]


def band_busy(profile: list[float], y: float, half: float) -> float:
    """Highest occupancy in the band y +- half (fractions of height)."""
    a, b = max(0, int((y - half) * BINS)), min(BINS, int(np.ceil((y + half) * BINS)))
    return max(profile[a:b], default=0.0)


def band_mean(profile: list[float] | None, y: float, half: float) -> float:
    """Average occupancy in the band y +- half: how much of the band is covered, not just whether any of it is."""
    if not profile:
        return 0.0
    a, b = max(0, int((y - half) * BINS)), min(BINS, int(np.ceil((y + half) * BINS)))
    return float(np.mean(profile[a:b])) if b > a else 0.0


def choose_y(profile: list[float] | None, preferred: float, candidates: list[float], half: float) -> tuple[float, bool]:
    """(y, found_free): the preferred height if free, else the free candidate closest to it."""
    if not profile:
        return preferred, True
    for y in sorted({preferred, *candidates}, key=lambda c: abs(c - preferred)):
        if band_busy(profile, y, half) < OCCUPIED:
            return y, True
    return preferred, False

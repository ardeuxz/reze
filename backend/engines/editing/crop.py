"""Face-aware 9:16 crop: one steady crop position per clip from the median face centre.

shortcut: one static crop per clip; add speaker-following keyframes (with smoothing) when two-speaker podcasts need it.
"""
import statistics
import urllib.request
from pathlib import Path

FACE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/"
                  "float16/1/blaze_face_short_range.tflite")
MIN_HIT_RATE = 0.3  # below this, faces are too rare to trust (gameplay, B-roll): use the centre


def face_model(models_dir: Path) -> Path | None:
    """Return the cached face model, or None when offline so rendering can use a centred crop."""
    p = models_dir / "blaze_face_short_range.tflite"
    if not p.is_file():
        models_dir.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".part")
        try:
            urllib.request.urlretrieve(FACE_MODEL_URL, tmp)
            tmp.replace(p)
        except OSError:
            tmp.unlink(missing_ok=True)
            return None
    return p


def face_center_x(video: Path, start_s: float, end_s: float, models_dir: Path, samples_per_s: float = 2.0,
                  check_cancel=lambda: None) -> tuple[float | None, float]:
    """Return (median face centre x as a fraction of width, or None, and the face hit rate)."""
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision

    model = face_model(models_dir)
    if model is None:
        return None, 0.0
    opts = vision.FaceDetectorOptions(base_options=mpp.BaseOptions(model_asset_path=str(model)),
                                      running_mode=vision.RunningMode.IMAGE, min_detection_confidence=0.5)
    cap = cv2.VideoCapture(str(video))  # read-only
    xs, frames = [], 0
    try:
        with vision.FaceDetector.create_from_options(opts) as det:
            t = start_s
            while t < end_s:
                check_cancel()
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
                ok, frame = cap.read()
                if not ok:
                    break
                frames += 1
                h, w = frame.shape[:2]
                if w > 640:
                    frame = cv2.resize(frame, (640, round(h * 640 / w)))
                img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                faces = det.detect(img).detections
                if faces:
                    b = max(faces, key=lambda d: d.bounding_box.width * d.bounding_box.height).bounding_box
                    xs.append((b.origin_x + b.width / 2) / frame.shape[1])
                t += 1 / samples_per_s
    finally:
        cap.release()
    hit = len(xs) / frames if frames else 0.0
    return (round(statistics.median(xs), 4) if xs and hit >= MIN_HIT_RATE else None), round(hit, 3)


def crop_box(src_w: int, src_h: int, x_center: float | None) -> tuple[int, int, int, int]:
    """9:16 crop window (w, h, x, y) in source pixels, even sizes, clamped inside the frame."""
    target = 9 / 16
    if src_w / src_h > target:  # wider than 9:16 (the usual 16:9 source): crop the sides
        cw, ch = int(src_h * target) // 2 * 2, src_h // 2 * 2
        cx = (x_center if x_center is not None else 0.5) * src_w
        x = int(min(max(cx - cw / 2, 0), src_w - cw))
        return cw, ch, x, 0
    cw, ch = src_w // 2 * 2, int(src_w / target) // 2 * 2  # taller than 9:16: crop top and bottom, keep centre
    return cw, min(ch, src_h // 2 * 2), 0, max(0, (src_h - ch) // 2)

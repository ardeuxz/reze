import cv2
import numpy as np

from engines.editing.burned_text import BINS, OCCUPIED, CAPTION_HALF, band_busy, occupancy, place


def frame(text_y: float | None, seed: int = 0) -> np.ndarray:
    """360x640 grey frame with soft noise and a horizon line; optional outlined caption centred at text_y."""
    rng = np.random.default_rng(seed)
    img = cv2.GaussianBlur((rng.random((640, 360)) * 90 + 60).astype(np.uint8), (9, 9), 0)
    cv2.line(img, (0, 400), (359, 400), 200, 2)  # a horizon or table edge: long, thin, no letters
    if text_y is not None:
        y = int(text_y * 640)
        for color, thick in ((0, 6), (255, 2)):  # black outline then white fill, like burned-in captions
            cv2.putText(img, "SO HERE IS THE DEAL", (14, y), cv2.FONT_HERSHEY_SIMPLEX, 0.85, color, thick)
    return img


def test_finds_caption_band_and_ignores_plain_background():
    prof = occupancy([frame(0.6, s) for s in range(8)])
    assert band_busy(prof, 0.59, 0.03) >= OCCUPIED
    clean = occupancy([frame(None, s) for s in range(8)])
    assert max(clean) < OCCUPIED  # noise and a horizon line are not text


def boxed_block(seed: int) -> np.ndarray:
    """Three caption lines in one dark box (the TikTok style the line rule missed), around 0.58-0.75."""
    img = frame(None, seed)
    cv2.rectangle(img, (20, 370), (340, 480), 20, -1)
    for i, t in enumerate(("YOU CAN'T KEEP COMPARING", "YOUR JOURNEY TO OTHER", "PEOPLE'S STORIES")):
        cv2.putText(img, t, (30, 400 + i * 32), cv2.FONT_HERSHEY_SIMPLEX, 0.7, 255, 2)
    return img


def test_boxed_multi_line_captions_are_found():
    prof = occupancy([boxed_block(s) for s in range(8)])
    assert band_busy(prof, 0.66, 0.06) >= OCCUPIED


def test_occasional_text_is_not_a_band():
    frames = [frame(0.6, 0), *[frame(None, s) for s in range(1, 8)]]  # text in 1 of 8 frames
    assert band_busy(occupancy(frames), 0.59, 0.03) < OCCUPIED


def test_captions_and_hook_move_off_detected_text():
    prof = [0.0] * BINS
    for i in range(int(0.56 * BINS), int(0.66 * BINS) + 1):  # burned captions around 0.6
        prof[i] = 0.9
    for i in range(int(0.25 * BINS), int(0.30 * BINS) + 1):  # a title around 0.27
        prof[i] = 0.9
    p = place(prof, 0.62, 0.12)
    assert p["caption_free"] and band_busy(prof, p["caption_y"], CAPTION_HALF) < OCCUPIED
    assert p["hook_free"] and p["hook_top"] + 0.14 <= 0.25  # the whole wrapped hook box clears the title
    assert place(None, 0.62, 0.12) == {"caption_y": 0.62, "caption_free": True, "caption_on_face": False,
                                       "hook_top": 0.12, "hook_free": True, "hook_on_face": False}


def test_no_free_spot_keeps_default_and_says_so():
    p = place([0.9] * BINS, 0.62, 0.12)
    assert p["caption_y"] == 0.62 and not p["caption_free"] and not p["hook_free"]


def band(lo: float, hi: float) -> list[float]:
    prof = [0.0] * BINS
    for i in range(int(lo * BINS), int(hi * BINS) + 1):
        prof[i] = 0.9
    return prof


def test_gaming_split_screen_hook_clears_both_facecam_and_text():
    # Real gaming sample layout: facecam face ~0.08-0.30, burned caption 0.23-0.31.
    p = place(band(0.23, 0.31), 0.62, 0.12, faces=band(0.08, 0.30))
    assert p["hook_free"] and not p["hook_on_face"]
    assert p["hook_top"] >= 0.31 and band_busy(band(0.08, 0.31), p["hook_top"] + 0.07, 0.07) < OCCUPIED


def test_talking_head_hook_covers_the_least_face():
    # Single talking head: face 0.10-0.52, burned captions 0.56-0.65. Nothing is clear of both, so the hook goes to
    # the spot covering the least face (the top edge), never onto the captions.
    p = place(band(0.56, 0.65), 0.62, 0.12, faces=band(0.10, 0.52))
    assert p["hook_top"] == 0.05 and p["hook_on_face"] and p["hook_free"]


def test_face_avoidance_never_wins_over_text():
    # Only a face-covering spot is free of text: use it, and say so, rather than covering the text.
    text = [0.9] * BINS
    for i in range(int(0.55 * BINS), int(0.7 * BINS) + 1):
        text[i] = 0.0
    p = place(text, 0.62, 0.12, faces=band(0.5, 0.75))
    assert p["caption_free"] and p["caption_on_face"]


def test_hook_keeps_a_gap_above_a_caption_box():
    # Real Taglish layout: boxed captions 0.60-0.81, face 0.12-0.48. A hook ending right at 0.60 touches the box.
    p = place(band(0.60, 0.81), 0.62, 0.12, faces=band(0.12, 0.48))
    assert p["hook_top"] + 0.14 + 0.02 <= 0.60 and p["caption_y"] + 0.045 + 0.02 <= 0.60

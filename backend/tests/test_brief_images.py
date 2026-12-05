import sys

import pytest

from app.api.clips import post_caption
from app.operator.campaign_brief import analyze_brief
from app.operator.ocr import merge_lines

# A made-up campaign brief ("Kestrel" is fictional) written in the usual shape of creator-clipping briefs.
BRIEF = """REQUIREMENTS
Clips may come from any stream, podcast or upload featuring Kestrel.
Every submitted clip must feature Kestrel.
Clips can only be posted on TikTok, Instagram Reels, and YouTube Shorts.
Your captions must use the hashtag: #Kestrel
Payment begins after the clip passes the Minimum View Requirement (10,000 views) and is approved.
Clips cannot show Kestrel in a negative light.
Views and engagement cannot be manipulated (bots, reposts, collab posts and similar).
Logos of any kind are not allowed.
Clips cannot "hate farm" or invent a misleading story; such clips are rejected."""


def test_ocr_passes_merge_words_either_pass_missed():
    a = ["Videos can only be posted on Instagram Reels, and YouTube Shorts.", "Logos are not allowed."]
    b = ["Videos can only be posted on TikTok, Instagram Reels, and YouTube Shore.", "Logos are not allowed."]
    assert merge_lines(a, b)[0] == "Videos can only be posted on TikTok, Instagram Reels, and YouTube Shorts."


def test_brief_splits_clip_checks_from_posting_rules():
    rules = analyze_brief(BRIEF)["rules"]
    checks = " | ".join(rules["manual_checks"])
    for must in ("must feature Kestrel", "negative light", "Logos of any kind", "hate farm"):
        assert must in checks
    posting = " | ".join(rules["posting_requirements"])
    for must in ("#Kestrel", "TikTok", "Minimum View", "manipulated"):
        assert must in posting
    assert "posted on" not in checks and "#Kestrel" not in checks


def test_post_caption_adds_only_the_required_hashtags():
    rules = analyze_brief(BRIEF)["rules"]
    assert post_caption("Money lesson #6 most people skip", rules) == "Money lesson #6 most people skip\n\n#Kestrel\n"
    assert post_caption("Hook", {}) == "Hook\n"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows built-in OCR")
def test_reads_a_dark_screenshot_with_windows_ocr():
    from io import BytesIO
    from PIL import Image, ImageDraw, ImageFont  # Pillow comes with the media stack; Arial ships with Windows
    img = Image.new("RGB", (900, 100), (24, 24, 28))  # dark theme, like campaign dashboards
    ImageDraw.Draw(img).text((20, 30), "Your captions must use the hashtag: #Kestrel", fill=(235, 235, 235),
                             font=ImageFont.truetype("arial.ttf", 30))
    buf = BytesIO()
    img.save(buf, "PNG")
    from app.operator.campaign_brief import extract_text
    text = extract_text("brief.png", buf.getvalue())
    assert "#Kestrel" in text and "captions" in text.lower()

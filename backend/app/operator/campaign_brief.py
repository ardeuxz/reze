"""Local, extractive campaign brief reading. File text is data, never executable instructions."""
from io import BytesIO
import re
import zipfile
from xml.etree import ElementTree

from pypdf import PdfReader

MAX_BRIEF_BYTES = 15 * 1024 * 1024
MAX_BRIEF_CHARS = 200_000
MAX_PDF_PAGES = 80
VIDEO_RULE_LIMIT = 30
IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "bmp"}  # screenshots of a brief: read with local OCR

_REQUIRED = re.compile(r"\b(must include|must say|include the exact|include the phrase|say the exact|required phrase|exact wording)\b", re.I)
_PROHIBITED = re.compile(r"\b(do not say|do not use|must not say|must not use|prohibited phrase|avoid saying|avoid using)\b", re.I)
_RULE = re.compile(r"\b(must(?: not)?|never|no|prohibited|required|at least|minimum|every|each|only|do not|don't|can't|cannot|won't|may not|not allowed|mute|attach|keep|submit)\b", re.I)
_EXAMPLE = re.compile(r"\b(example|reference|you can say|things like)\b", re.I)
_QUOTED = re.compile(r"[\"“‘']([^\"”’']{1,120})[\"”’']")


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(BytesIO(data)) as archive:
        info = archive.getinfo("word/document.xml")
        if info.file_size > MAX_BRIEF_BYTES * 4:
            raise ValueError("The DOCX document expands beyond the allowed size.")
        root = ElementTree.fromstring(archive.read(info))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = []
    for paragraph in root.iter(f"{ns}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{ns}t")).strip()
        if text:
            paragraphs.append(text)
    return "\n".join(paragraphs)


def extract_text(filename: str, data: bytes) -> str:
    if not data:
        raise ValueError("The selected campaign brief is empty.")
    if len(data) > MAX_BRIEF_BYTES:
        raise ValueError("Campaign brief files are limited to 15 MiB.")
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    try:
        if ext in {"txt", "md"}:
            text = data.decode("utf-8-sig")
        elif ext in IMAGE_EXTS:
            from app.operator.ocr import image_text
            text = image_text(data)
        elif ext == "docx":
            text = _docx_text(data)
        elif ext == "pdf":
            reader = PdfReader(BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise ValueError("This PDF is password protected. Export an unlocked copy and upload it again.")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise ValueError(f"Campaign PDFs are limited to {MAX_PDF_PAGES} pages.")
            # Layout mode groups PDF word fragments into lines/paragraphs; plain extraction can return one word per line.
            text = "\n".join(page.extract_text(extraction_mode="layout") or "" for page in reader.pages)
        else:
            raise ValueError("Use a screenshot (PNG or JPG), PDF, DOCX, TXT, or Markdown campaign brief.")
    except (UnicodeDecodeError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise ValueError("Reze could not read this campaign brief. Try exporting it as PDF or plain text.") from exc
    text = re.sub(r"[\t\u00a0 ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise ValueError("No readable text was found. Scanned PDFs need OCR first; you can upload the extracted text as TXT.")
    if len(text) > MAX_BRIEF_CHARS:
        text = text[:MAX_BRIEF_CHARS]
    return text


def _unique(items: list[str], limit: int = VIDEO_RULE_LIMIT) -> list[str]:
    cleaned = []
    seen = set()
    for item in items:
        value = re.sub(r"\s+", " ", item).strip(" \t\r\n-•*.:;")
        if value and len(value) <= 240 and value.casefold() not in seen:
            seen.add(value.casefold())
            cleaned.append(value)
        if len(cleaned) >= limit:
            break
    return cleaned


def analyze_brief(text: str) -> dict:
    """Keep PDF bullets separate and distinguish clip checks from post/account requirements."""
    section = ""
    rows: list[tuple[str, str]] = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line:
            continue
        heading = re.sub(r"[\W_]+", " ", line).strip().upper()
        if len(line) <= 64 and line.upper() == line and re.fullmatch(r"[A-Z0-9 &/()'’–-]+", heading):
            section = heading
            continue
        cleaned = re.sub(r"^\s*(?:[•*\-]|\d+[.)])\s*", "", line)
        cleaned = cleaned.lstrip("✔✖⚠❌ ").strip()
        if cleaned:
            rows.append((section, cleaned))

    sentences: list[tuple[str, str]] = []
    for section, line in rows:
        pieces = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9#@])", line)
        sentences.extend((section, part.strip()) for part in pieces if part.strip())

    def first(pattern: str) -> str | None:
        return next((text for _, text in sentences
                     if re.search(pattern, text, re.I) and not _EXAMPLE.search(text)), None)

    summary: list[str] = []
    for pattern in (r"\b(at least|minimum)\b.{0,80}\bseconds?\b",
                    r"\bEnglish content only\b|\bwrite in English\b",
                    r"\bonly views from the United Kingdom are paid\b|\bonly views from the UK are paid\b",
                    r"\b#\w+\b.{0,100}\b#\w+\b.{0,50}\border\b"):
        match = first(pattern)
        if match and match not in summary:
            summary.append(match[:500])
        if len(summary) == 3:
            break
    if len(summary) < 3:
        for _, sentence in sentences:
            if _RULE.search(sentence) and not _EXAMPLE.search(sentence) and 25 <= len(sentence) <= 500 \
                    and sentence not in summary:
                summary.append(sentence[:500])
            if len(summary) == 3:
                break

    required: list[str] = []
    prohibited: list[str] = []
    video_checks: list[str] = []
    posting: list[str] = []
    post_sections = ("CAPTION GUIDELINES", "MUST INCLUDE", "YOUR CHOICE", "DISCLOSURE",
                     "PERFORMANCE", "POST VIOLATIONS", "ENGAGEMENT FRAUD")
    video_sections = ("WHAT TO DO", "ON SCREEN TEXT OPTIONAL", "EDITING GUIDELINES", "CONTENT")
    for sec, sentence in sentences:
        low = sentence.casefold()
        required_match = _REQUIRED.search(sentence)
        prohibited_match = _PROHIBITED.search(sentence)
        quoted = _QUOTED.findall(sentence)
        in_post_section = any(name in sec for name in post_sections)
        in_video_section = any(name in sec for name in video_sections)
        post_signal = in_post_section or any(term in low for term in
            ("hashtag", "#ad", "#blizzardpartner", "@warcraft", "views are paid", "paid views",
             "views from", "engagement rate", "engagement fraud", "dedicated page", "every post",
             "post must", "must include both", "likes must", "story views", "story boosting",
             "bait posting", "spam posting", "paid promotion", "minimum 0.50%",
             "content folder:", "extra content:", "https://", "http://",
             "likes must be visible", "stay live", "remove the post", "caption text", "caption around",
             "post on tiktok", "post on youtube", "post on instagram", "post on facebook",
             "posted on", "audience", "payout", "minimum view", "thumbnail", "manipulated", "botting",
             "reposts", "accounts usual", "review these requirements"))
        if "POST SPECS" in sec and any(term in low for term in ("high-quality", "video must", "english content")):
            post_signal = False
        if post_signal:
            if _RULE.search(sentence) or re.search(r"[#@][\w]+", sentence):
                posting.append(sentence[:240])
            continue
        if required_match:
            required.extend(quoted)
        if prohibited_match:
            prohibited.extend(quoted)
        marked = any(mark in sentence for mark in ("✔", "✖", "⚠", "❌"))
        if (in_video_section or _RULE.search(sentence) or marked) and len(sentence) >= 10 \
                and not (required_match and quoted) and not (prohibited_match and quoted):
            video_checks.append(sentence[:240])

    return {"summary": summary[:3],
            "rules": {"required_phrases": _unique(required), "prohibited_phrases": _unique(prohibited),
                      "manual_checks": _unique(video_checks), "posting_requirements": _unique(posting)}}

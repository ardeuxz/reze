"""Contracts between ingest, analysis and moment discovery (plan section 8)."""
from typing import Literal

from pydantic import BaseModel, Field

LanguageMode = Literal["en", "tl", "auto", "taglish-prompted"]


class SourceSpec(BaseModel):
    schema_version: int = 2  # 2: width/height are the displayed size (rotation applied)
    sha256: str
    size_bytes: int
    duration_s: float
    width: int | None
    height: int | None
    fps: float | None
    has_audio: bool
    video_codec: str | None
    audio_codec: str | None


class TranscriptionConfig(BaseModel):
    """Everything that changes a transcript. Stored as a config snapshot; its hash is part of the cache key."""
    schema_version: int = 1
    model: str
    compute_type: str
    device: str
    beam_size: int = 5
    language_mode: LanguageMode = "auto"
    hotwords: str | None = None
    vad_filter: bool = True
    condition_on_previous_text: bool = False
    low_prob_threshold: float = 0.5


class Word(BaseModel):
    w: str
    s: float
    e: float
    p: float
    low: bool = False  # probability below the review threshold


class Segment(BaseModel):
    idx: int
    start_s: float
    end_s: float
    text: str
    word_start_idx: int
    word_end_idx: int  # exclusive
    avg_prob: float | None


class TranscriptDoc(BaseModel):
    """Stored as JSON on disk (words_path)."""
    schema_version: int = 1
    language_mode: LanguageMode
    detected_language: str | None
    detected_language_prob: float | None
    words: list[Word]
    segments: list[Segment]


class CampaignHints(BaseModel):
    """Week 1 subset of CampaignConfig: terms that boost moments and act as transcription hotwords.
    The full versioned campaign model with source passages arrives with the parser in Week 3."""
    schema_version: int = 1
    sponsor: str | None = None
    keywords: list[str] = Field(default_factory=list)

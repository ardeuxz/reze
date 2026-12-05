"""EditDecisionList: everything a render needs, stored on an immutable clip revision (plan section 8, step 6)."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Crop(BaseModel):
    # fit: keep the whole original frame, centred on a blurred copy of itself (gameplay where context matters)
    mode: Literal["face", "center", "manual", "fit"] = "face"
    background: Literal["blur", "black", "white"] = "blur"  # fit only: what fills around the kept frame
    # Horizontal centre of the crop window as a fraction of source width (0..1). Set by face analysis or by hand.
    x_center: float | None = Field(default=None, ge=0, le=1)
    face_hit_rate: float | None = None  # share of sampled frames with a face, recorded by the analysis


class Captions(BaseModel):
    enabled: bool = True
    style: Literal["word_pop", "clean", "background", "outlined"] = "word_pop"
    words_per_line: int = Field(default=3, ge=1, le=6)
    y: float = Field(default=0.62, ge=0.1, le=0.9)  # vertical position, fraction of height (mid-lower safe zone)
    uppercase: bool = True
    font: str = "Arial"  # shortcut: system font; bundle an OFL font (Inter/Manrope) when styles grow
    size: int = Field(default=84, ge=32, le=160)  # px at 1920 height
    highlight: str = "#A68CF0"
    avoid_burned_text: bool = True  # move captions/hook off text already in the footage (detected per render)


class Hook(BaseModel):
    enabled: bool = True
    text: str | None = Field(default=None, max_length=120)
    seconds: float = Field(default=2.5, ge=0.5, le=8)
    # box: white box for the first seconds; title: creator-native line pinned at the top for the whole clip
    style: Literal["box", "title"] = "box"


class EditDecisionList(BaseModel):
    schema_version: int = 1
    source_id: str
    transcript_id: str
    start_s: float = Field(ge=0)
    end_s: float = Field(gt=0)
    aspect: Literal["9:16"] = "9:16"  # 9:16 first (owner decision); more presets later
    crop: Crop = Field(default_factory=Crop)
    captions: Captions = Field(default_factory=Captions)
    hook: Hook = Field(default_factory=Hook)
    loudness_lufs: float = Field(default=-14.0, ge=-24, le=-9)

    @model_validator(mode="after")
    def _times(self):
        if self.end_s - self.start_s < 1.0:
            raise ValueError("clip must be at least 1 s long")
        if self.end_s - self.start_s > 180:
            raise ValueError("clip longer than 180 s: short-form clips only")
        return self

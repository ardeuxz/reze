"""User-editable local editing preferences (plain JSON, no secrets or inferred user profile)."""
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import get_settings


class EditingPreferences(BaseModel):
    crop_mode: Literal["face", "center", "manual"] = "face"
    caption_style: Literal["word_pop", "clean", "background", "outlined"] = "word_pop"
    words_per_line: int = Field(default=3, ge=1, le=6)
    caption_y: float = Field(default=0.62, ge=0.1, le=0.9)
    loudness_lufs: float = Field(default=-14.0, ge=-24, le=-9)
    avoid_burned_text: bool = True


def _path() -> Path:
    return get_settings().data_dir / "operator" / "editing-preferences.json"


def load_preferences() -> EditingPreferences:
    path = _path()
    if not path.is_file():
        return EditingPreferences()
    return EditingPreferences.model_validate_json(path.read_text(encoding="utf-8"))


def save_preferences(value: EditingPreferences) -> EditingPreferences:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value.model_dump(), indent=2), encoding="utf-8")
    temp.replace(path)
    return value

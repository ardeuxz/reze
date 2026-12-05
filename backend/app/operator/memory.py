"""Small local Markdown memory vault. Notes are user-confirmed data, never executable instructions."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

import yaml
from pydantic import BaseModel, Field, model_validator

from app.core.config import get_settings


class MemoryStyleProfile(BaseModel):
    crop_mode: Literal["face", "center", "manual"] = "center"
    caption_style: Literal["word_pop", "clean", "background", "outlined"] = "word_pop"
    words_per_line: int = Field(default=3, ge=1, le=6)
    caption_y: float = Field(default=0.62, ge=0.1, le=0.9)
    hook_enabled: bool = True
    visual_only_captions: bool = False
    min_clip_s: float = Field(default=10.0, ge=8, le=20)
    max_clip_s: float = Field(default=15.0, ge=10, le=25)
    preserve_source_audio: bool = True

    @model_validator(mode="after")
    def valid_range(self):
        if self.max_clip_s < self.min_clip_s:
            raise ValueError("max clip length must be at least the minimum")
        return self


class MemoryNoteIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    body: str = Field(min_length=3, max_length=3000)
    scope: Literal["global", "campaign", "category"] = "global"
    project_id: str | None = Field(default=None, max_length=36)
    category: Literal["talking_head", "podcast", "gaming", "documentary", "educational", "entertainment"] | None = None
    style_profile: MemoryStyleProfile | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if self.scope == "campaign" and not self.project_id:
            raise ValueError("campaign memory needs a project")
        if self.scope == "category" and not self.category:
            raise ValueError("category memory needs a footage category")
        if self.style_profile and self.scope != "category":
            raise ValueError("a style profile must be category-scoped")
        return self


def _notes_dir() -> Path:
    return get_settings().data_dir / "memory" / "notes"


def _parse(path: Path) -> dict | None:
    try:
        raw = path.read_text(encoding="utf-8")
        if not raw.startswith("---\n"):
            return None
        _, front, body = raw.split("---", 2)
        meta = yaml.safe_load(front) or {}
        if not isinstance(meta, dict) or meta.get("status") != "confirmed":
            return None
        profile = meta.get("style_profile")
        if profile is not None:
            profile = MemoryStyleProfile.model_validate(profile).model_dump()
        return {"id": path.stem, **meta, "body": body.strip(), "style_profile": profile}
    except (OSError, ValueError, yaml.YAMLError):
        return None


def list_notes(query: str = "", project_id: str | None = None,
               category: str | None = None, include_all: bool = False) -> list[dict]:
    root = _notes_dir()
    if not root.is_dir():
        return []
    q = query.strip().casefold()
    notes = [note for path in root.glob("*.md") if (note := _parse(path))]
    notes = [n for n in notes if not q or q in (n["title"] + " " + n["body"]).casefold()]
    notes = [n for n in notes if include_all or n["scope"] == "global"
             or (n["scope"] == "campaign" and project_id and n.get("project_id") == project_id)
             or (n["scope"] == "category" and category and n.get("category") == category)]
    return sorted(notes, key=lambda n: n.get("updated_at", ""), reverse=True)


def add_note(note: MemoryNoteIn) -> dict:
    root = _notes_dir()
    root.mkdir(parents=True, exist_ok=True)
    ident = uuid4().hex
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta = {"title": note.title.strip(), "scope": note.scope, "project_id": note.project_id,
            "category": note.category, "status": "confirmed", "source": "owner-confirmed",
            "created_at": now, "updated_at": now,
            "style_profile": note.style_profile.model_dump() if note.style_profile else None}
    data = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False) + "---\n\n" + note.body.strip() + "\n"
    destination = root / f"{ident}.md"
    temp = destination.with_suffix(".tmp")
    temp.write_text(data, encoding="utf-8")
    temp.replace(destination)
    return {"id": ident, **meta, "body": note.body.strip()}


def load_style_profile(category: str | None) -> MemoryStyleProfile | None:
    if not category:
        return None
    matches = [n for n in list_notes(category=category) if n.get("style_profile")]
    if not matches:
        return None
    return MemoryStyleProfile.model_validate(matches[0]["style_profile"])

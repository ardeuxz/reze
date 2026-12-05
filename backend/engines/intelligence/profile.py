"""Load scoring profiles (YAML data in <repo>/profiles)."""
from pathlib import Path

import yaml

from app.core.config import REPO_ROOT

PROFILES_DIR = REPO_ROOT / "profiles"


def load_profile(name: str = "default", directory: Path = PROFILES_DIR) -> dict:
    p = directory / f"{name}.yaml"
    if not p.is_file():
        raise FileNotFoundError(f"profile not found: {p}")
    return yaml.safe_load(p.read_text(encoding="utf-8"))

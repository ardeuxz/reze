"""StorageBackend: the database stores paths relative to a storage root (docs/decisions/0002-conventions.md)."""
import json
from pathlib import Path, PurePosixPath
from typing import Protocol


class StorageBackend(Protocol):
    def abs_path(self, rel: str) -> Path: ...
    def write_json(self, rel: str, obj) -> str: ...
    def read_json(self, rel: str): ...
    def exists(self, rel: str) -> bool: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = Path(root)

    def abs_path(self, rel: str) -> Path:
        p = PurePosixPath(rel)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"storage paths must be relative and inside the root: {rel!r}")
        return self.root.joinpath(*p.parts)

    def ensure_parent(self, rel: str) -> Path:
        p = self.abs_path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def write_json(self, rel: str, obj) -> str:
        p = self.ensure_parent(rel)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)  # atomic on the same volume, so a crash never leaves half a file
        return rel

    def write_bytes(self, rel: str, data: bytes) -> str:
        p = self.ensure_parent(rel)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(p)
        return rel

    def read_json(self, rel: str):
        return json.loads(self.abs_path(rel).read_text(encoding="utf-8"))

    def exists(self, rel: str) -> bool:
        return self.abs_path(rel).exists()

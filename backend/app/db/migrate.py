"""Run Alembic migrations programmatically (app start-up and tests)."""
import sqlite3
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND = Path(__file__).resolve().parents[2]


def _cfg(db_path: Path) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"db={db_path}"]})()
    return cfg


def upgrade(db_path: Path, revision: str = "head") -> None:
    command.upgrade(_cfg(db_path), revision)


def downgrade(db_path: Path, revision: str) -> None:
    command.downgrade(_cfg(db_path), revision)


def current_revision(db_path: Path) -> str | None:
    if not db_path.is_file():
        return None
    with sqlite3.connect(db_path) as conn:
        try:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.OperationalError:
            return None
    return row[0] if row else None


def backup_if_upgrading(db_path: Path, backup_dir: Path) -> Path | None:
    """Copy the live database before applying a new migration to it (sqlite backup API: consistent under WAL)."""
    cur = current_revision(db_path)
    head = ScriptDirectory.from_config(_cfg(db_path)).get_current_head()
    if cur is None or cur == head:
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / f"clipper-{datetime.now():%Y%m%d-%H%M%S}-rev{cur}.db"
    with sqlite3.connect(db_path) as src, sqlite3.connect(dest) as dst:
        src.backup(dst)
    return dest

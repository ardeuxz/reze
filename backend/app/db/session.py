"""Engine and session factory. SQLite in WAL mode with foreign keys on."""
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.db import audit  # noqa: F401  (registers the flush guard)

_engine: Engine | None = None
_factory: sessionmaker | None = None


def _on_connect(dbapi_conn, _record):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


def init_engine(db_path: Path) -> Engine:
    global _engine, _factory
    db_path.parent.mkdir(parents=True, exist_ok=True)
    _engine = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    event.listen(_engine, "connect", _on_connect)
    _factory = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("database not initialised: call init_engine first")
    return _engine


@contextmanager
def session_scope():
    if _factory is None:
        raise RuntimeError("database not initialised: call init_engine first")
    s: Session = _factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def get_session():
    """FastAPI dependency. Always use Depends(get_session, scope="function"): the commit must finish before the
    response is sent, or a client's next request can miss the write and a failed commit would still return 2xx."""
    with session_scope() as s:
        yield s

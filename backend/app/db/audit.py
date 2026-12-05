"""The single write path for audited entities (docs/decisions/0003-audit-trail.md).

`create` and `update` change the row and append a decision_events row in the same session, so both land in one
transaction. A flush guard rejects any insert or update of an audited model that did not come through here.
"""
import hashlib
import json

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from app.core.ids import utcnow

ACTORS = {"ai", "heuristic", "human", "system"}
_REGISTERED = "audit_registered"


class AuditViolation(RuntimeError):
    pass


def _audited_types():
    from app.db.models import AUDITED
    return AUDITED


def _jsonable(v):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    return str(v)


def snapshot(obj) -> dict:
    """All column values of a row, JSON-safe."""
    return {c.key: _jsonable(getattr(obj, c.key)) for c in inspect(obj).mapper.column_attrs}


def _register(session: Session, obj) -> None:
    session.info.setdefault(_REGISTERED, set()).add(id(obj))


def _event(session, obj, event_type, actor, before, after, reason, run_id, actor_detail):
    from app.db.models import DecisionEvent
    if actor not in ACTORS:
        raise ValueError(f"unknown actor {actor!r}")
    session.add(DecisionEvent(
        entity_type=obj.__tablename__, entity_id=obj.id, event_type=event_type, actor=actor,
        actor_detail=actor_detail, before=before, after=after, reason=reason, run_id=run_id))


def create(session: Session, obj, *, actor: str, event_type: str = "created", reason: str | None = None,
           run_id: str | None = None, actor_detail: str | None = None):
    fill_defaults(obj)  # assigns id, created_at etc. now, so the event snapshot is complete
    session.add(obj)
    _register(session, obj)
    session.flush()  # insert now: models have FKs without relationship(), so flush order must follow call order
    _event(session, obj, event_type, actor, None, snapshot(obj), reason, run_id, actor_detail)
    return obj


def update(session: Session, obj, changes: dict, *, actor: str, event_type: str = "updated",
           reason: str | None = None, run_id: str | None = None, actor_detail: str | None = None):
    """Apply `changes` (column -> new value). Records only fields that actually change. Returns the diff."""
    before, after = {}, {}
    for k, v in changes.items():
        if k not in {c.key for c in inspect(obj).mapper.column_attrs}:
            raise AttributeError(f"{obj.__tablename__} has no column {k!r}")
        old = getattr(obj, k)
        if _jsonable(old) != _jsonable(v):
            before[k], after[k] = _jsonable(old), _jsonable(v)
    if not after:
        return {}
    _register(session, obj)
    if hasattr(obj, "updated_at") and "updated_at" not in changes:
        before["updated_at"], after["updated_at"] = obj.updated_at, utcnow()
        changes = {**changes, "updated_at": after["updated_at"]}
    for k, v in changes.items():
        setattr(obj, k, v)
    _event(session, obj, event_type, actor, before, after, reason, run_id, actor_detail)
    return after


def fill_defaults(obj) -> None:
    """Apply Python-side column defaults now, so the 'created' event holds the real values (id, created_at...)."""
    for col in obj.__table__.columns:
        if getattr(obj, col.key, None) is None and col.default is not None:
            arg = col.default.arg
            # SQLAlchemy wraps Python callables as fn(context)
            setattr(obj, col.key, arg(None) if callable(arg) else arg)


@event.listens_for(Session, "before_flush")
def _guard(session: Session, _ctx, _instances):
    audited = _audited_types()
    allowed = session.info.get(_REGISTERED, set())
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, audited) and id(obj) not in allowed:
            if obj in session.dirty and not session.is_modified(obj, include_collections=False):
                continue
            raise AuditViolation(
                f"{type(obj).__name__} written outside app.db.audit (use audit.create/audit.update)")


@event.listens_for(Session, "after_commit")
@event.listens_for(Session, "after_rollback")
def _reset(session: Session):
    session.info.pop(_REGISTERED, None)


def config_hash(content: dict) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def snapshot_config(session: Session, kind: str, content: dict) -> str:
    """Store a config by content hash; existing hashes are a no-op. Returns the hash."""
    from app.db.models import ConfigSnapshot
    h = config_hash(content)
    if session.get(ConfigSnapshot, h) is None:
        session.add(ConfigSnapshot(sha256=h, kind=kind, content=content))
    return h

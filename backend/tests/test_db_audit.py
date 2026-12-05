import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core.ids import uuid7
from app.db import audit, migrate
from app.db.models import Candidate, DecisionEvent, Project, SourceVideo, Transcript
from app.db.session import session_scope


def test_uuid7_version_variant_and_order():
    ids = [uuid7() for _ in range(200)]
    for i in ids:
        u = uuid.UUID(i)
        assert u.version == 7
        assert u.variant == uuid.RFC_4122
    # Strictly increasing, even within one millisecond (audit replay depends on this order).
    assert ids == sorted(ids) and len(set(ids)) == len(ids)


def _make_candidate(s):
    p = Project(name="p")
    s.add(p)
    s.flush()
    src = audit.create(s, SourceVideo(project_id=p.id, original_path="C:/a b/x.mp4", sha256="0" * 64),
                       actor="system")
    t = audit.create(s, Transcript(source_id=src.id, model="tiny", compute_type="int8", language_mode="en",
                                   words_path="t/w.json", input_hash="h"), actor="system")
    c = audit.create(s, Candidate(project_id=p.id, source_id=src.id, transcript_id=t.id, start_s=1.0, end_s=20.0,
                                  target="punchline", selection_rationale="r", score_total=50, confidence=0.5,
                                  rank=1), actor="heuristic")
    return c


def test_create_and_update_write_events_in_same_transaction(db):
    with session_scope() as s:
        c = _make_candidate(s)
        cid = c.id
    with session_scope() as s:
        c = s.get(Candidate, cid)
        diff = audit.update(s, c, {"adjusted_start_s": 2.5, "status": "modified"}, actor="human", reason="tighter")
        assert set(diff) == {"adjusted_start_s", "status", "updated_at"}
        assert audit.update(s, c, {"status": "modified"}, actor="human") == {}  # no change, no event
    with session_scope() as s:
        evs = s.query(DecisionEvent).filter_by(entity_id=cid).order_by(DecisionEvent.created_at).all()
        assert [e.event_type for e in evs] == ["created", "updated"]
        before = {k: v for k, v in evs[1].before.items() if k != "updated_at"}
        assert before == {"adjusted_start_s": None, "status": "proposed"}
        assert evs[1].actor == "human" and evs[1].reason == "tighter"


def test_direct_write_to_audited_model_is_rejected(db):
    with session_scope() as s:
        c = _make_candidate(s)
        cid = c.id
    with pytest.raises(audit.AuditViolation):
        with session_scope() as s:
            s.get(Candidate, cid).status = "accepted"
    with pytest.raises(audit.AuditViolation):
        with session_scope() as s:
            p = s.query(Project).first()
            s.add(SourceVideo(project_id=p.id, original_path="C:/y.mp4"))


def test_decision_events_are_append_only(db):
    with session_scope() as s:
        _make_candidate(s)
    with db.connect() as conn:
        with pytest.raises((IntegrityError, OperationalError), match="append-only"):
            conn.execute(text("UPDATE decision_events SET reason='x'"))
        with pytest.raises((IntegrityError, OperationalError), match="append-only"):
            conn.execute(text("DELETE FROM decision_events"))


def test_replay_rebuilds_candidate_from_events(db):
    with session_scope() as s:
        cid = _make_candidate(s).id
    with session_scope() as s:
        c = s.get(Candidate, cid)
        audit.update(s, c, {"adjusted_end_s": 18.0}, actor="human")
    with session_scope() as s:
        c = s.get(Candidate, cid)
        audit.update(s, c, {"status": "accepted", "chosen_hook_id": "h1"}, actor="human")
    with session_scope() as s:
        state: dict = {}
        for e in s.query(DecisionEvent).filter_by(entity_id=cid).order_by(DecisionEvent.created_at,
                                                                           DecisionEvent.id):
            state.update(e.after)
        assert state == audit.snapshot(s.get(Candidate, cid))


def test_config_snapshot_is_content_addressed(db):
    with session_scope() as s:
        h1 = audit.snapshot_config(s, "transcription", {"model": "x", "beam": 5})
        h2 = audit.snapshot_config(s, "transcription", {"beam": 5, "model": "x"})
        assert h1 == h2


def test_migration_downgrade_and_upgrade(settings):
    migrate.upgrade(settings.db_path)
    migrate.downgrade(settings.db_path, "base")
    migrate.upgrade(settings.db_path)

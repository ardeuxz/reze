import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import audit
from app.db.models import SourceVideo, Transcript
from app.db.session import session_scope
from app.jobs.pipelines import step_discover, storage
from app.jobs.runner import StepContext
from app.main import create_app
from tests.test_moments import LINES, make_doc


@pytest.fixture
def client(db):
    with TestClient(create_app(start_runner=False)) as c:
        yield c


@pytest.fixture
def seeded(client, tmp_path):
    """A project with one source, a synthetic transcript and discovered candidates (no FFmpeg or GPU)."""
    video = tmp_path / "my clip.mp4"
    video.write_bytes(b"not really a video")
    pid = client.post("/api/v1/projects", json={"name": "Test"}).json()["id"]
    r = client.post(f"/api/v1/projects/{pid}/sources", json={"path": str(video), "analyze": False})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    doc = make_doc(LINES)
    with session_scope() as s:
        src = s.get(SourceVideo, sid)
        audit.update(s, src, {"sha256": "a" * 64, "duration_s": doc.words[-1].e + 1}, actor="system")
        t = Transcript(source_id=sid, model="synthetic", compute_type="-", language_mode="en", words_path="x",
                       input_hash="h", word_count=len(doc.words))
        audit.fill_defaults(t)
        t.words_path = storage().write_json(f"transcripts/{t.id}.json", doc.model_dump())
        audit.create(s, t, actor="system")
    step_discover(StepContext(job_id="j", target_id=sid, params={}, cancel_event=threading.Event()))
    return pid, sid


def test_failed_commit_is_an_error_not_a_success(db, monkeypatch):
    """Regression: the session used to commit after the response was sent, so a failed write still returned 201."""
    from sqlalchemy.orm import Session
    with TestClient(create_app(start_runner=False), raise_server_exceptions=False) as c:
        def boom(self):
            raise RuntimeError("disk full")
        monkeypatch.setattr(Session, "commit", boom)
        r = c.post("/api/v1/projects", json={"name": "never saved"})
        monkeypatch.undo()
        assert r.status_code == 500
        assert all(p["name"] != "never saved" for p in c.get("/api/v1/projects").json())


def test_error_shape(client):
    r = client.get("/api/v1/projects/nope")
    assert r.status_code == 404
    assert set(r.json()) >= {"code", "message", "detail"} and r.json()["code"] == "not_found"
    r = client.post("/api/v1/projects", json={"name": ""})
    assert r.status_code == 422 and r.json()["code"] == "invalid_request"


def test_add_source_validates_path(client, tmp_path):
    pid = client.post("/api/v1/projects", json={"name": "P"}).json()["id"]
    r = client.post(f"/api/v1/projects/{pid}/sources", json={"path": str(tmp_path / "missing.mp4")})
    assert r.status_code == 400 and r.json()["code"] == "file_not_found"
    txt = tmp_path / "notes.txt"
    txt.write_text("x")
    r = client.post(f"/api/v1/projects/{pid}/sources", json={"path": str(txt)})
    assert r.json()["code"] == "unsupported_file"


def test_upload_source_copies_video_into_local_library(client, settings):
    pid = client.post("/api/v1/projects", json={"name": "Uploads"}).json()["id"]
    content = b"fake video bytes"
    response = client.post(f"/api/v1/projects/{pid}/sources/upload", params={"filename": "sample.mp4"},
                           content=content, headers={"Content-Type": "application/octet-stream"})
    assert response.status_code == 201, response.text
    source = response.json()
    path = Path(source["original_path"])
    assert path.is_relative_to(settings.data_dir / "uploads" / pid)
    assert path.read_bytes() == content and source["size_bytes"] == len(content)
    assert source["job_id"] is None


def test_upload_source_rejects_unsupported_and_empty_uploads(client):
    pid = client.post("/api/v1/projects", json={"name": "Uploads"}).json()["id"]
    bad = client.post(f"/api/v1/projects/{pid}/sources/upload", params={"filename": "notes.txt"}, content=b"x")
    assert bad.status_code == 400 and bad.json()["code"] == "unsupported_file"
    empty = client.post(f"/api/v1/projects/{pid}/sources/upload", params={"filename": "empty.mp4"}, content=b"")
    assert empty.status_code == 400 and empty.json()["code"] == "empty_upload"


def test_candidates_are_editable_and_every_edit_is_logged(client, seeded):
    pid, sid = seeded
    cands = client.get(f"/api/v1/projects/{pid}/candidates").json()
    assert len(cands) >= 5
    c = cands[0]
    assert c["selection_rationale"] and c["evidence"] and c["hooks"]

    r = client.patch(f"/api/v1/candidates/{c['id']}", json={"adjusted_start_s": c["start_s"] + 0.5,
                                                            "reason": "trim breath"})
    assert r.status_code == 200 and r.json()["status"] == "modified"
    assert r.json()["start_s"] == c["start_s"]  # machine value kept

    hook = c["hooks"][-1]["id"]
    r = client.patch(f"/api/v1/candidates/{c['id']}", json={"chosen_hook_id": hook, "status": "accepted"})
    assert r.json()["chosen_hook_id"] == hook
    assert [h["chosen"] for h in r.json()["hooks"]].count(True) == 1

    bad = client.patch(f"/api/v1/candidates/{c['id']}", json={"adjusted_end_s": c["start_s"] + 0.6})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_times"

    trail = client.get(f"/api/v1/candidates/{c['id']}/audit").json()
    kinds = [(e["entity_type"], e["event_type"], e["actor"]) for e in trail]
    assert ("candidates", "created", "heuristic") in kinds
    assert sum(1 for k in kinds if k == ("candidates", "updated", "human")) == 2
    assert any(e["reason"] == "trim breath" for e in trail)
    assert any(k[0] == "hook_options" and k[2] == "human" for k in kinds)


def test_blind_protocol_and_hit_rate(client, seeded):
    pid, sid = seeded
    ev = client.post("/api/v1/evaluations", json={"name": "week1", "source_ids": [sid]}).json()
    r = client.get(f"/api/v1/projects/{pid}/candidates")
    assert r.status_code == 423 and r.json()["code"] == "blind_protocol"
    assert client.post(f"/api/v1/evaluations/{ev['id']}/lock").status_code == 400  # no picks yet

    client.post(f"/api/v1/evaluations/{ev['id']}/moments", json={"source_id": sid, "start_s": 0, "end_s": 12})
    client.post(f"/api/v1/evaluations/{ev['id']}/moments", json={"source_id": sid, "start_s": 500, "end_s": 510})
    assert client.get(f"/api/v1/evaluations/{ev['id']}/report").status_code == 423
    assert client.post(f"/api/v1/evaluations/{ev['id']}/lock").status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/candidates").status_code == 200

    rep = client.get(f"/api/v1/evaluations/{ev['id']}/report").json()
    assert rep["picks"] == 2 and rep["anecdotal"] is True
    assert rep["hit_rate_top10"].endswith("of 2")
    late = client.post(f"/api/v1/evaluations/{ev['id']}/moments",
                       json={"source_id": sid, "start_s": 20, "end_s": 30}).json()
    assert late["entered_before_ai_results"] is False


def test_bridge_retries_then_needs_human(client, seeded):
    _, sid = seeded
    call = client.post("/api/v1/ai/bridge/prompt", json={"source_id": sid, "top_n": 3}).json()
    assert "Candidates:" in call["prompt"]
    for left in (2, 1, 0):
        r = client.post("/api/v1/ai/bridge/response", json={"call_id": call["call_id"], "text": "no json here"})
        assert r.status_code == 422 and r.json()["detail"]["attempts_left"] == left
    assert r.json()["detail"]["status"] == "needs_human"
    r = client.post("/api/v1/ai/bridge/response", json={"call_id": call["call_id"], "text": "{}"})
    assert r.status_code == 409


def test_bridge_valid_reply_rescores_and_logs_ai_actor(client, seeded):
    pid, sid = seeded
    call = client.post("/api/v1/ai/bridge/prompt", json={"source_id": sid, "top_n": 2}).json()
    cands = client.get(f"/api/v1/projects/{pid}/candidates").json()
    sent = [c["id"] for c in cands[:2]]
    reply = {"schema_version": 1, "rankings": [
        {"candidate_id": sent[1], "score": 97, "rationale": "Best standalone thought with a clean payoff.",
         "hooks": ["The 10% rule nobody teaches"]},
        {"candidate_id": sent[0], "score": 60, "rationale": "Good but the ending trails off a little.",
         "hooks": ["Why you never save"]}]}
    r = client.post("/api/v1/ai/bridge/response",
                    json={"call_id": call["call_id"], "text": f"```json\n{json.dumps(reply)}\n```"})
    assert r.status_code == 200, r.text
    after = client.get(f"/api/v1/projects/{pid}/candidates").json()
    assert after[0]["id"] == sent[1] and after[0]["scored_by"] == "ai" and after[0]["rank"] == 1
    assert any(h["source"] == "ai" for h in after[0]["hooks"])
    trail = client.get(f"/api/v1/candidates/{sent[1]}/audit").json()
    assert any(e["actor"] == "ai" and e["event_type"] == "ai_ranked" for e in trail)

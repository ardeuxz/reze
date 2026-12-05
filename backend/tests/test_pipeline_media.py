"""End-to-end on a real clip: real FFmpeg and Whisper 'tiny'. Skipped when the sample or FFmpeg is missing."""
import os
import shutil
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.db import audit
from app.db.models import Candidate, HookOption, Job, Project, Run, SourceVideo, Transcript
from app.db.session import session_scope
from app.jobs import pipelines  # noqa: F401  (registers pipelines)
from app.jobs.runner import JobRunner
from engines.ingest.probe import sha256_file

SAMPLE = Path(os.environ.get("CLIPPER_TEST_SAMPLE", r"C:\clipper-week0\week0\samples\gaming_en_01.mp4"))

pytestmark = [pytest.mark.media, pytest.mark.gpu]


@pytest.fixture
def sample(tmp_path):
    if not SAMPLE.is_file() or not get_settings().ffmpeg_path.is_file():
        pytest.skip("sample clip or FFmpeg not available")
    d = tmp_path / "footage with spaces"
    d.mkdir()
    p = d / "gaming clip.mp4"
    shutil.copy2(SAMPLE, p)
    return p


def test_analyze_job_end_to_end(db, sample, settings):
    # This test checks the pipeline, not the RAM gate (covered in test_jobs.py). 'tiny' needs ~0.2 GB, so don't let
    # a busy laptop's free-RAM level decide the result.
    settings.transcribe_min_free_ram_gb = 0.0
    before_hash, before_mtime = sha256_file(sample), sample.stat().st_mtime_ns
    with session_scope() as s:
        p = Project(name="e2e")
        s.add(p)
        s.flush()
        src = audit.create(s, SourceVideo(project_id=p.id, original_path=str(sample), language_mode="auto"),
                           actor="human")
        sid = src.id
    run = JobRunner()
    jid = run.enqueue("analyze", sid, {"whisper_model": "tiny"}, resource="gpu")
    run.run_until_idle(timeout=900)
    with session_scope() as s:
        j = s.get(Job, jid)
        assert j.status == "done", j.error
        assert j.completed_steps == ["probe", "audio", "proxy", "transcribe", "discover"]
        src = s.get(SourceVideo, sid)
        assert src.duration_s and src.width and src.status == "candidates_ready"
        t = s.query(Transcript).filter_by(source_id=sid).one()
        assert t.word_count > 0
        run_rec = s.get(Run, t.run_id)
        assert run_rec.params["chunk_plan"]["chunks"], "chunk boundaries recorded"
        cands = s.query(Candidate).filter_by(source_id=sid).all()
        assert cands, "at least one candidate"
        assert all(c.selection_rationale for c in cands)
        assert s.query(HookOption).filter(HookOption.candidate_id.in_([c.id for c in cands])).count() > 0
    # Source immutability (CLAUDE.md): same bytes, same mtime.
    assert sha256_file(sample) == before_hash and sample.stat().st_mtime_ns == before_mtime

    # Re-running is a cache hit: no new transcript or candidates.
    jid2 = run.enqueue("analyze", sid, {"whisper_model": "tiny"})
    run.run_until_idle(timeout=300)
    with session_scope() as s:
        assert s.get(Job, jid2).status == "done"
        assert s.query(Transcript).filter_by(source_id=sid).count() == 1
        assert s.query(Candidate).filter_by(source_id=sid, status="superseded").count() == 0
        cid = s.query(Candidate).filter_by(source_id=sid).order_by(Candidate.rank).first().id

    # Week 2: candidate -> clip -> draft and final renders, through the API and the real job runner.
    from fastapi.testclient import TestClient
    from app.jobs import render  # noqa: F401  (registers the render pipeline)
    from app.main import create_app
    settings.ffmpeg_render_min_free_ram_gb = 0.0
    with TestClient(create_app(start_runner=False)) as client:
        clip = client.post(f"/api/v1/candidates/{cid}/clip").json()
        assert client.patch(f"/api/v1/candidates/{cid}", json={"status": "accepted"}).status_code == 200
        for kind, size in (("draft", "720x1280"), ("final", "1080x1920")):
            r = client.post(f"/api/v1/clips/{clip['id']}/render", json={"kind": kind}).json()
            run.run_until_idle(timeout=600)
            r = next(x for x in client.get(f"/api/v1/clips/{clip['id']}").json()["renders"] if x["id"] == r["id"])
            assert r["status"] == "done", (r.get("error"), r.get("checks"))
            assert r["checks"]["resolution"]["value"] == size and r["checks"]["audio"]["ok"]
            assert r["checks"]["duration"]["ok"], r["checks"]["duration"]
            assert r["checks"]["loudness"]["value"] is not None
            f = client.get(f"/api/v1/renders/{r['id']}/file")
            assert f.status_code == 200 and f.content[4:8] == b"ftyp"
        again = client.post(f"/api/v1/clips/{clip['id']}/render", json={"kind": "final"}).json()
        assert again["cached"] is True
    assert sha256_file(sample) == before_hash  # still untouched after rendering


def test_autopilot_makes_ready_to_post_clips(db, sample, settings):
    """Autopilot on real footage: analyze -> niche -> top clips -> 1080p finals, no manual approval needed."""
    settings.transcribe_min_free_ram_gb = 0.0
    settings.ffmpeg_render_min_free_ram_gb = 0.0
    from fastapi.testclient import TestClient
    from app.db.models import Clip, Render
    from app.jobs import render  # noqa: F401
    from app.main import create_app
    with TestClient(create_app(start_runner=False)) as client:
        pid = client.post("/api/v1/autopilot/project").json()["id"]
        sid = client.post(f"/api/v1/projects/{pid}/sources", json={"path": str(sample), "analyze": False}).json()["id"]
        jid = client.post("/api/v1/autopilot", json={"source_id": sid, "clips": 2}).json()["job_id"]
        with session_scope() as s:  # the tiny model keeps the test light; the app uses the approved model
            s.get(Job, jid).params = {**s.get(Job, jid).params, "whisper_model": "tiny"}
        run = JobRunner()
        run.run_until_idle(timeout=1200)
        with session_scope() as s:
            job = s.get(Job, jid)
            assert job.status == "done", job.error
            assert s.get(SourceVideo, sid).suggested_category, "niche detected"
            renders = s.query(Render).join(Clip, Clip.id == Render.clip_id).filter(Clip.source_id == sid).all()
            assert renders and all(r.kind == "final" and r.status == "done" for r in renders), \
                [(r.kind, r.status, r.error) for r in renders]
            assert all(s.get(Candidate, s.get(Clip, r.clip_id).candidate_id).status == "accepted" for r in renders)
            rid = renders[0].id
        runs = client.get("/api/v1/autopilot/runs").json()
        assert runs[0]["clips"] and runs[0]["niche_label"]
        assert client.get(f"/api/v1/renders/{rid}/file").status_code == 200  # final, downloadable without clicks
        assert client.get(f"/api/v1/renders/{rid}/export").status_code == 200

from app.api import mascot
from app.core.ids import utcnow
from app.db.models import Job
from app.db.session import session_scope
from tests.test_api import client, seeded  # noqa: F401  (fixtures)


def test_custom_art_overrides_default(client, tmp_path, monkeypatch):
    (tmp_path / "default").mkdir()
    (tmp_path / "custom").mkdir()
    (tmp_path / "default" / "done.png").write_bytes(b"\x89PNGdefault")
    monkeypatch.setattr(mascot, "ART", tmp_path)
    assert client.get("/api/v1/mascot/done.png").content.endswith(b"default")
    (tmp_path / "custom" / "done.png").write_bytes(b"\x89PNGcustom")
    assert client.get("/api/v1/mascot/done.png").content.endswith(b"custom")
    assert client.get("/api/v1/mascot").json()["done"] == "custom"
    assert client.get("/api/v1/mascot/thinking.png").json()["code"] == "no_art"
    assert client.get("/api/v1/mascot/..%2Fsecrets.png").status_code == 404


def test_repository_ships_every_default_pose():
    for pose in mascot.POSES:
        assert (mascot.ART / "default" / f"{pose}.png").is_file(), pose


def test_companion_prefs_persist_and_corner_resets_position(client):
    assert client.get("/api/v1/companion").json()["visible"] is True
    mascot.save_prefs(mascot.CompanionPrefs(x=300, y=200))
    r = client.patch("/api/v1/companion", json={"visible": False}).json()
    assert r["visible"] is False and r["x"] == 300
    r = client.patch("/api/v1/companion", json={"corner": "bottom-right"}).json()
    assert r["corner"] == "bottom-right" and r["x"] is None
    assert client.get("/api/v1/companion").json()["visible"] is False


def test_status_follows_real_job_state(client, seeded):
    _, sid = seeded
    assert client.get("/api/v1/companion/status").json()["busy"] is False
    with session_scope() as s:
        j = Job(type="analyze", target_id=sid, status="running", step="transcribe", progress=0.4)
        s.add(j)
        s.flush()
        jid = j.id
    st = client.get("/api/v1/companion/status").json()
    assert st["state"] == "writing" and st["busy"] and st["progress"] == 0.4 and "my clip.mp4" in st["line"]
    assert st["color"] == mascot.STATE_COLORS["writing"] and st["active"] is True
    for step, state in (("probe", "importing"), ("proxy", "running"), ("discover", "thinking")):
        with session_scope() as s:
            s.get(Job, jid).step = step
        assert client.get("/api/v1/companion/status").json()["state"] == state
    with session_scope() as s:
        j = s.get(Job, jid)
        j.status, j.waiting_reason = "waiting", "waiting for RAM: 2.1 GB free, needs 3.0 GB."
    st = client.get("/api/v1/companion/status").json()
    assert st["state"] == "paused" and st["active"] is False and st["progress"] is None and "RAM" in st["detail"]
    with session_scope() as s:
        j = s.get(Job, jid)
        j.status, j.finished_at = "done", utcnow()
    st = client.get("/api/v1/companion/status").json()
    assert st["state"] == "done" and not st["busy"] and "clip moments ready" in st["line"]

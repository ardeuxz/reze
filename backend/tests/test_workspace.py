import sqlite3

import pytest

from app.api.workspace import redact
from app.core.instance import AlreadyRunning, InstanceLock
from app.db import migrate
from app.main import UI_DIST
from tests.test_api import client, seeded  # noqa: F401  (fixtures)


def test_health(client):
    r = client.get("/api/v1/system/health").json()
    assert r["ok"] is True and r["pid"] > 0
    assert r["features"]["dashboard_approval_pipeline"] is True
    assert r["features"]["local_operator_chat"] is True


def test_operator_chat_plan_accepts_post_method(client):
    response = client.post("/api/v1/operator/chat/plan", json={})
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_dashboard_uses_real_data_and_counts_exports(client, seeded):
    pid, sid = seeded
    d = client.get("/api/v1/dashboard").json()
    assert d["counts"]["projects"] == 1 and d["counts"]["sources"] == 1
    assert d["counts"]["candidates"] >= 5 and d["counts"]["accepted"] == 0
    assert d["counts"]["pending_approval"] >= 5
    assert d["pending_approvals"] and d["pending_approvals"][0]["project_name"] == "Test"
    assert d["counts"]["exports"] == 0 and d["unavailable"] == {}
    cid = client.get(f"/api/v1/projects/{pid}/candidates").json()[0]["id"]
    client.patch(f"/api/v1/candidates/{cid}", json={"status": "accepted"})
    d = client.get("/api/v1/dashboard").json()
    assert d["counts"]["accepted"] == 1
    assert d["counts"]["pending_approval"] == d["counts"]["candidates"] - 1
    top = d["recent_activity"][0]
    assert top["actor"] == "human" and top["source_name"] == "my clip.mp4" and top["project_name"] == "Test"
    assert "status" in top["changed"]
    assert top["before"] is not None and top["after"] is not None
    # Machine-created hooks and candidates are not listed one by one.
    assert all(e["actor"] in ("human", "ai") or e["entity_type"] == "source_videos" for e in d["recent_activity"])


def test_rename_archive_and_list(client, seeded):
    pid, _ = seeded
    r = client.patch(f"/api/v1/projects/{pid}", json={"name": "Renamed"}).json()
    assert r["name"] == "Renamed" and r["source_count"] == 1 and r["candidate_count"] >= 5
    assert client.get("/api/v1/workspace/projects?q=renam").json()["total"] == 1
    client.patch(f"/api/v1/projects/{pid}", json={"status": "archived"})
    assert client.get("/api/v1/workspace/projects").json()["total"] == 0
    assert client.get("/api/v1/workspace/projects?include_archived=true").json()["total"] == 1
    assert client.get("/api/v1/dashboard").json()["counts"]["projects"] == 0


def test_project_history_has_events_and_jobs(client, seeded):
    pid, _ = seeded
    h = client.get(f"/api/v1/projects/{pid}/history").json()
    kinds = {(e["entity_type"], e["event_type"]) for e in h["events"]}
    assert ("source_videos", "registered") in kinds and ("candidates", "created") not in kinds
    full = client.get(f"/api/v1/projects/{pid}/history?full=true").json()
    assert ("candidates", "created") in {(e["entity_type"], e["event_type"]) for e in full["events"]}
    assert isinstance(h["jobs"], list)


def test_metrics_shape(client):
    m = client.get("/api/v1/system/metrics").json()
    assert 0 <= m["cpu_pct"] <= 100 and m["ram"]["total_gb"] > 0
    assert m["gpu"] is None or "util_pct" in m["gpu"]


@pytest.mark.parametrize("line,leak", [
    ("calling with api_key=sk-abcdefghijklmnop", "sk-abcdefghijklmnop"),
    ("Authorization: Bearer123456", "Bearer123456"),
    ("token = abc.def.ghi", "abc.def.ghi"),
    ("ANTHROPIC key sk-ant-REALSECRET1234", "REALSECRET1234"),
])
def test_logs_redact_secrets(line, leak):
    assert leak not in redact(line) and "[redacted]" in redact(line)


def test_second_backend_cannot_take_the_lock(tmp_path):
    a, b = InstanceLock(tmp_path / "backend.lock"), InstanceLock(tmp_path / "backend.lock")
    a.acquire()
    with pytest.raises(AlreadyRunning):
        b.acquire()
    a.release()
    b.acquire()  # free again once the first one stops
    b.release()


def test_database_is_backed_up_before_a_new_migration(settings):
    migrate.upgrade(settings.db_path, "0001")
    with sqlite3.connect(settings.db_path) as c:
        c.execute("INSERT INTO projects (id, workspace_id, name, platform_target, status, created_at) "
                  "VALUES ('p1','local','keep me','tiktok','active','2026-11-29T00:00:00Z')")
    backup = migrate.backup_if_upgrading(settings.db_path, settings.data_dir / "backups")
    assert backup is not None and backup.is_file()
    with sqlite3.connect(backup) as c:
        assert c.execute("SELECT name FROM projects").fetchone() == ("keep me",)
    migrate.upgrade(settings.db_path)
    assert migrate.backup_if_upgrading(settings.db_path, settings.data_dir / "backups") is None  # at head


@pytest.mark.skipif(not (UI_DIST / "index.html").is_file(), reason="frontend not built")
def test_built_ui_is_served_and_api_404s_stay_json(client):
    r = client.get("/projects/some-id")  # client-side route
    assert r.status_code == 200 and "<div id=\"root\">" in r.text
    r = client.get("/api/v1/does-not-exist")
    assert r.status_code == 404 and r.json()["code"] == "not_found"

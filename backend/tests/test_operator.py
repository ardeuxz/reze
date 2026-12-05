import json
import threading
import zipfile
from io import BytesIO

from app.core.storage import LocalStorage
from app.db.models import Job, Render
from app.db.session import session_scope
from app.jobs.pipelines import step_prepare_drafts
from app.jobs.runner import StepContext
from app.operator.memory import load_style_profile, list_notes
from tests.test_api import client, seeded  # noqa: F401


def test_operator_skill_preview_confirmation_and_local_preferences(client, seeded):
    _, sid = seeded
    skills = client.get("/api/v1/operator/skills").json()
    assert [s["id"] for s in skills] == ["video_clipping", "short_form_editor"]
    assert skills[0]["permissions"]["source_files"] == "read-only"
    editor = skills[1]
    assert "Whop campaigns" in editor["prompt"] and "YouTube Shorts is out of scope" in editor["prompt"]
    assert "B-roll" in editor["prompt"] and "do not claim" in editor["prompt"].lower()
    assert any("one explicit owner action" in gate for gate in editor["approval_gates"])
    assert client.get("/api/v1/operator/preferences").json()["loudness_lufs"] == -14.0
    body = {"crop_mode": "center", "caption_style": "clean", "words_per_line": 4, "caption_y": 0.7,
            "loudness_lufs": -15, "avoid_burned_text": False}
    assert client.put("/api/v1/operator/preferences", json=body).json() == body
    plan = client.post("/api/v1/operator/tasks/preview", json={"action": "analyze_source", "source_id": sid}).json()
    assert plan["steps"] == ["probe", "audio", "proxy", "transcribe", "discover"] and plan["external_api_cost"] == 0
    not_confirmed = client.post("/api/v1/operator/tasks", json={"action": "analyze_source", "source_id": sid})
    assert not_confirmed.status_code == 409 and not_confirmed.json()["code"] == "confirmation_required"
    started = client.post("/api/v1/operator/tasks", json={"action": "analyze_source", "source_id": sid,
                                                          "confirmed": True})
    assert started.status_code == 202 and started.json()["job_id"]
    reused = client.post("/api/v1/operator/tasks", json={"action": "analyze_source", "source_id": sid,
                                                         "confirmed": True})
    assert reused.json()["reused"] and reused.json()["job_id"] == started.json()["job_id"]
    with session_scope() as s:
        s.get(Job, started.json()["job_id"]).status = "done"

    prepare = {"skill_id": "short_form_editor", "action": "prepare_drafts", "source_id": sid, "top_n": 2}
    plan = client.post("/api/v1/operator/tasks/preview", json=prepare).json()
    assert plan["draft_count"] == 2 and plan["external_api_cost"] == 0
    assert plan["steps"][-4:] == ["render_draft_1", "render_draft_2", "run_campaign_checks",
                                  "pause_for_owner_approval"]
    queued = client.post("/api/v1/operator/tasks", json={**prepare, "confirmed": True})
    assert queued.status_code == 202 and queued.json()["plan"]["action"] == "prepare_drafts"
    assert client.post("/api/v1/operator/tasks", json={**prepare, "confirmed": True}).json()["reused"]
    step_prepare_drafts(StepContext(job_id=queued.json()["job_id"], target_id=sid, params={"top_n": 2},
                                    cancel_event=threading.Event()))
    result = client.get(f"/api/v1/jobs/{queued.json()['job_id']}").json()["result"]
    assert result["workflow"] == "prepare_drafts" and len(result["clips"]) == 2
    assert all(item["clip_id"] and item["revision_id"] and item["render_id"] for item in result["clips"])
    assert all(item["status"] != "accepted" for item in result["clips"])


def test_confirmed_category_memory_is_local_and_loads_style_profile(client):
    response = client.post("/api/v1/operator/memory/notes", json={
        "title": "Gaming format", "body": "Use the established word-pop style for spoken clips.",
        "scope": "category", "category": "gaming",
        "style_profile": {"crop_mode": "center", "caption_style": "word_pop", "words_per_line": 3,
                          "caption_y": 0.62, "hook_enabled": True, "visual_only_captions": False,
                          "min_clip_s": 10, "max_clip_s": 15, "preserve_source_audio": True},
    })
    assert response.status_code == 201
    assert "Gaming format" in [n["title"] for n in client.get("/api/v1/operator/memory/notes").json()]
    profile = load_style_profile("gaming")
    assert profile and profile.crop_mode == "center" and profile.words_per_line == 3
    assert any(p.name.endswith(".md") for p in __import__("app.operator.memory", fromlist=["_notes_dir"])._notes_dir().glob("*.md"))


def test_campaign_batch_preview_is_bounded_and_requires_confirmation(client, seeded):
    pid, _ = seeded
    preview = client.post(f"/api/v1/operator/projects/{pid}/batch/preview").json()
    assert preview["limit"] == 5 and preview["ready_count"] == 1
    assert preview["eligible_count"] == 1 and preview["sources"][0]["name"] == "my clip.mp4"
    blocked = client.post(f"/api/v1/operator/projects/{pid}/batch")
    assert blocked.status_code == 409 and blocked.json()["code"] == "confirmation_required"


def test_operator_natural_language_edit_endpoint_creates_revision_and_draft_job(client, seeded):
    pid, sid = seeded
    candidate = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    clip = client.post(f"/api/v1/candidates/{candidate['id']}/clip").json()
    changed = client.post("/api/v1/operator/chat/apply-edit", json={
        "source_id": sid, "changes": {"captions": {"style": "outlined"}},
    })
    assert changed.status_code == 200, changed.text
    latest = client.get(f"/api/v1/clips/{clip['id']}").json()
    assert latest["current_revision"]["edit_decisions"]["captions"]["style"] == "outlined"
    assert changed.json()["render"]["kind"] == "draft"


def test_campaign_check_is_revision_bound_and_final_render_is_gated(client, seeded, settings):
    pid, sid = seeded
    cand = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    assert client.patch(f"/api/v1/candidates/{cand['id']}", json={"status": "accepted"}).status_code == 200
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    clip_id = clip["id"]
    clip = client.post(f"/api/v1/clips/{clip_id}/revisions", json={"hook_text": "Required exact phrase"}).json()
    rules = {"required_phrases": ["Required exact phrase"], "prohibited_phrases": ["guaranteed"],
             "manual_checks": ["Disclosure is visible"], "posting_requirements": []}
    assert client.put(f"/api/v1/projects/{pid}/campaign-rules", json=rules).json() == rules
    check = client.post(f"/api/v1/clips/{clip_id}/compliance/check").json()
    assert check["status"] == "pending"
    assert [x["passed"] for x in check["findings"] if x["kind"] != "manual_check" and x["kind"] != "rules_snapshot"] == [True, True]
    assert client.post(f"/api/v1/clips/{clip_id}/render", json={"kind": "final"}).status_code == 409
    approved = client.post(f"/api/v1/clips/{clip_id}/compliance/review", json={"decision": "approved", "note": "Reviewed video manually"})
    assert approved.status_code == 201
    final = client.post(f"/api/v1/clips/{clip_id}/render", json={"kind": "final"})
    assert final.status_code == 202
    fs = LocalStorage(settings.data_dir)
    render_path = f"renders/{final.json()['id']}/clip.mp4"
    fs.ensure_parent(render_path).write_bytes(b"approved final")
    with session_scope() as s:
        row = s.get(Render, final.json()["id"])
        row.status, row.path = "done", render_path
    assert client.get(f"/api/v1/renders/{final.json()['id']}/file").status_code == 200
    changed = {**rules, "required_phrases": ["updated phrase"]}
    client.put(f"/api/v1/projects/{pid}/campaign-rules", json=changed)
    blocked = client.post(f"/api/v1/clips/{clip_id}/render", json={"kind": "final"})
    assert blocked.status_code == 409 and blocked.json()["code"] == "compliance_review_required"
    assert client.get(f"/api/v1/renders/{final.json()['id']}/file").status_code == 409


def test_approve_and_render_is_one_explicit_owner_gate(client, seeded, settings):
    pid, sid = seeded
    cand = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    clip_id = clip["id"]
    rules = {"required_phrases": ["phrase not in transcript"], "prohibited_phrases": [],
             "manual_checks": ["Disclosure is visible"]}
    client.put(f"/api/v1/projects/{pid}/campaign-rules", json=rules)
    check = client.post(f"/api/v1/clips/{clip_id}/compliance/check").json()
    assert check["status"] == "pending"
    draft = client.post(f"/api/v1/clips/{clip_id}/render", json={"kind": "draft"}).json()
    fs = LocalStorage(settings.data_dir)
    render_path = f"renders/{draft['id']}/clip.mp4"
    fs.ensure_parent(render_path).write_bytes(b"draft preview")
    with session_scope() as s:
        row = s.get(Render, draft["id"])
        row.status, row.path = "done", render_path

    body = {"note": "I reviewed the draft and campaign checks."}
    approved = client.post(f"/api/v1/clips/{clip_id}/approve-and-render", json=body)
    assert approved.status_code == 202, approved.text
    assert approved.json()["candidate_status"] == "accepted"
    assert approved.json()["compliance_status"] == "approved"
    assert approved.json()["render"]["kind"] == "final"
    assert client.get(f"/api/v1/clips/{clip_id}").json()["status"] == "approved"


def test_approve_and_render_requires_a_completed_draft(client, seeded):
    pid, _ = seeded
    cand = client.get(f"/api/v1/projects/{pid}/candidates").json()[0]
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    response = client.post(f"/api/v1/clips/{clip['id']}/approve-and-render",
                           json={"note": "I reviewed the clip."})
    assert response.status_code == 409 and response.json()["code"] == "draft_required"


def test_export_package_contains_mp4_captions_and_report(client, seeded, settings):
    pid, sid = seeded
    cand = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    render = client.post(f"/api/v1/clips/{clip['id']}/render", json={"kind": "draft"}).json()
    fs = LocalStorage(settings.data_dir)
    path = f"renders/{render['id']}/clip.mp4"
    fs.ensure_parent(path).write_bytes(b"synthetic mp4")
    with session_scope() as s:
        row = s.get(Render, render["id"])
        row.status, row.path, row.checks = "done", path, {"resolution": {"ok": True}}
    response = client.get(f"/api/v1/renders/{render['id']}/export")
    assert response.status_code == 200
    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {"clip.mp4", "captions.srt", "captions.txt", "hook.txt", "post-caption.txt",
                                              "render-report.json"}
        assert archive.read("clip.mp4") == b"synthetic mp4"
        assert "revision_id" in json.loads(archive.read("render-report.json"))

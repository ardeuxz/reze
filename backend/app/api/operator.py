"""Explicit skill discovery and task execution over Reze's existing resumable job queue."""
import json
from datetime import datetime, timezone
from typing import Literal
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.api.errors import ApiError, not_found
from app.db.models import EvaluationSession, Job, Project, SourceVideo, Transcript
from app.db.session import get_session
from app.jobs.runner import JobRunner
from app.operator.preferences import EditingPreferences, load_preferences, save_preferences
from app.operator.skills import list_skills
from app.operator.memory import MemoryNoteIn, add_note, list_notes
from app.operator.media_category import suggest_category
from app.operator.chat import plan_request
from app.schemas.media import CampaignHints
from app.core.config import get_settings

router = APIRouter(prefix="/api/v1")


class ChatPlanIn(BaseModel):
    message: str = Field(min_length=2, max_length=2000)
    source_id: str = Field(min_length=1, max_length=36)


@router.post("/operator/chat/plan")
def chat_plan(body: ChatPlanIn, s: Session = Depends(get_session, scope="function")):
    source = s.get(SourceVideo, body.source_id)
    if source is None:
        raise not_found("source", body.source_id)
    project = s.get(Project, source.project_id)
    try:
        plan = plan_request(body.message, Path(source.original_path).name,
                            (project.campaign_rules or {}).get("brief_summary", []) if project else [])
    except (RuntimeError, ValueError) as exc:
        raise ApiError(503, "local_ai_unavailable", str(exc)) from exc
    if plan.action == "edit_clip":
        from app.db.models import Clip
        if not s.query(Clip).filter_by(source_id=source.id).first():
            plan.action = "clarify"
            plan.changes = {}
            plan.reply = "I don’t have a draft for that video yet. Ask me to prepare drafts first, then I can apply supported edits."
    return {**plan.model_dump(), "source_id": source.id,
            "skill_id": "short_form_editor" if plan.action == "prepare_drafts" else "video_clipping"}


class ChatEditIn(BaseModel):
    source_id: str = Field(min_length=1, max_length=36)
    changes: dict


@router.post("/operator/chat/apply-edit")
def chat_apply_edit(body: ChatEditIn, s: Session = Depends(get_session, scope="function")):
    from app.api.clips import RevisionIn, _enqueue_render, add_revision
    from app.db.models import Clip
    if set(body.changes) - {"start_s", "end_s", "crop", "captions", "hook"}:
        raise ApiError(400, "unsupported_edit", "Reze can only change clip timing, crop, captions, or hook fields")
    clip = s.query(Clip).filter_by(source_id=body.source_id).order_by(Clip.created_at.desc()).first()
    if clip is None:
        raise ApiError(409, "draft_required", "prepare a draft before asking Reze to change its edit")
    if not body.changes:
        raise ApiError(400, "empty_edit", "Reze did not provide any supported edit changes")
    add_revision(clip.id, RevisionIn(changes=body.changes, note="Natural-language edit requested in Operator"), s)
    render = _enqueue_render(s, clip, "draft")
    return {"clip_id": clip.id, "clip_title": _clip_title(s, clip), "render": render}


def _clip_title(s: Session, clip) -> str:
    project = s.get(Project, clip.project_id)
    return project.name if project else "Clip"


@router.get("/operator/memory/notes")
def memory_notes(query: str = "", project_id: str | None = None, category: str | None = None):
    return list_notes(query=query, project_id=project_id, category=category, include_all=True)


@router.post("/operator/memory/notes", status_code=201)
def create_memory_note(body: MemoryNoteIn, s: Session = Depends(get_session, scope="function")):
    if body.project_id and s.get(Project, body.project_id) is None:
        raise not_found("project", body.project_id)
    return add_note(body)


def _batch_path(batch_id: str) -> Path:
    return get_settings().data_dir / "operator" / "batches" / f"{batch_id}.json"


def _batch_manifest(batch_id: str) -> dict:
    path = _batch_path(batch_id)
    if not path.is_file():
        raise not_found("batch", batch_id)
    return json.loads(path.read_text(encoding="utf-8"))


def _batch_status(manifest: dict, s: Session) -> dict:
    rows = []
    for item in manifest["items"]:
        job = s.get(Job, item["job_id"])
        rows.append({**item, "status": job.status if job else "missing", "step": job.step if job else None,
                     "progress": job.progress if job else 0, "error": job.error if job else None,
                     "waiting_reason": job.waiting_reason if job else None})
    states = [r["status"] for r in rows]
    terminal = {"done", "failed", "cancelled", "missing"}
    overall = ("failed" if any(x in {"failed", "missing"} for x in states) else "done") \
        if states and all(x in terminal for x in states) else "running"
    return {"id": manifest["id"], "project_id": manifest["project_id"], "created_at": manifest["created_at"],
            "status": overall, "items": rows}


@router.post("/operator/projects/{project_id}/batch/preview")
def preview_project_batch(project_id: str, s: Session = Depends(get_session, scope="function")):
    project = s.get(Project, project_id)
    if project is None:
        raise not_found("project", project_id)
    sources = s.query(SourceVideo).filter_by(project_id=project_id).order_by(SourceVideo.created_at, SourceVideo.id).all()
    ready = [src for src in sources if Path(src.original_path).is_file()]
    locked = {source_id for ev in s.query(EvaluationSession).filter(EvaluationSession.picks_locked_at.is_(None)).all()
              for source_id in (ev.source_ids or [])}
    active = {job.target_id: job.type for job in s.query(Job).filter(Job.status.in_(("queued", "running", "waiting")),
                                                                       Job.type.in_(("analyze", "discover", "prepare_drafts"))).all()}
    eligible = [src for src in ready if src.id not in locked and active.get(src.id) not in ("analyze", "discover")]
    return {"project_id": project_id, "project_name": project.name, "limit": 5,
            "source_count": len(sources), "ready_count": min(5, len(eligible)), "eligible_count": len(eligible),
            "locked_count": sum(src.id in locked for src in ready),
            "active_analysis_count": sum(active.get(src.id) in ("analyze", "discover") for src in ready),
            "sources": [{"id": x.id, "name": Path(x.original_path).name, "duration_s": x.duration_s,
                         "category": x.confirmed_category,
                         "category_suggestion": suggest_category(Path(x.original_path).name, project.name, project.campaign_rules or {})
                             if not x.confirmed_category else None} for x in eligible[:5]],
            "omitted_count": max(0, len(eligible) - 5), "missing_count": len(sources) - len(ready),
            "note": "Starts the existing sequential prepare_drafts jobs. Heavy steps wait for configured RAM limits. Review and approve every draft before export."}


@router.post("/operator/projects/{project_id}/batch", status_code=202)
def start_project_batch(project_id: str, confirmed: bool = False, s: Session = Depends(get_session, scope="function")):
    preview = preview_project_batch(project_id, s)
    if not confirmed:
        raise ApiError(409, "confirmation_required", "review the batch preview and set confirmed=true to start")
    items = []
    for src in s.query(SourceVideo).filter_by(project_id=project_id).order_by(SourceVideo.created_at, SourceVideo.id).all():
        if not Path(src.original_path).is_file() or any(src.id in (ev.source_ids or []) for ev in
                s.query(EvaluationSession).filter(EvaluationSession.picks_locked_at.is_(None)).all()):
            continue
        active = s.query(Job).filter(Job.target_id == src.id, Job.type == "prepare_drafts",
                       Job.status.in_(("queued", "running", "waiting"))).order_by(Job.created_at.desc()).first()
        analyzing = s.query(Job).filter(Job.target_id == src.id, Job.type.in_(("analyze", "discover")),
                       Job.status.in_(("queued", "running", "waiting"))).first()
        if analyzing and not active:
            continue
        job_id = active.id if active else JobRunner.enqueue("prepare_drafts", src.id,
                    params={"top_n": 3, "profile": "default"}, resource="gpu")
        items.append({"source_id": src.id, "source_name": Path(src.original_path).name,
                      "job_id": job_id, "reused": active is not None})
        if len(items) >= 5:
            break
    ident = uuid4().hex
    manifest = {"id": ident, "project_id": project_id, "created_at": datetime.now(timezone.utc).isoformat(),
                "items": items}
    path = _batch_path(ident)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    temp.replace(path)
    return {**_batch_status(manifest, s), "preview": preview}


@router.get("/operator/batches/{batch_id}")
def project_batch_status(batch_id: str, s: Session = Depends(get_session, scope="function")):
    return _batch_status(_batch_manifest(batch_id), s)


@router.get("/operator/skills")
def skills():
    return list_skills()


@router.get("/operator/preferences")
def get_preferences():
    return load_preferences().model_dump()


@router.put("/operator/preferences")
def put_preferences(body: EditingPreferences):
    return save_preferences(body).model_dump()


class TaskIn(BaseModel):
    skill_id: Literal["video_clipping", "short_form_editor"] = "video_clipping"
    action: Literal["analyze_source", "discover_candidates", "prepare_drafts"]
    source_id: str = Field(min_length=1, max_length=36)
    top_n: int = Field(default=3, ge=1, le=3)
    confirmed: bool = False

    @model_validator(mode="after")
    def skill_matches_action(self):
        if (self.action == "prepare_drafts") != (self.skill_id == "short_form_editor"):
            raise ValueError("prepare_drafts requires short_form_editor; analysis tasks use video_clipping")
        return self


def _block_blind_evaluation(s: Session, source_id: str) -> None:
    if any(source_id in (evaluation.source_ids or []) for evaluation in
           s.query(EvaluationSession).filter(EvaluationSession.picks_locked_at.is_(None)).all()):
        raise ApiError(423, "blind_protocol", "lock your evaluation picks before Reze prepares AI-ranked clips")


def _task_plan(body: TaskIn, source: SourceVideo) -> dict:
    if body.action == "analyze_source":
        steps = ["probe", "audio", "proxy", "transcribe", "discover"]
    elif body.action == "discover_candidates":
        steps = ["discover"]
    else:
        steps = ["probe", "audio", "proxy", "transcribe", "discover", "select_top_candidates",
                 "create_immutable_drafts", *(f"render_draft_{i}" for i in range(1, body.top_n + 1)),
                 "run_campaign_checks", "pause_for_owner_approval"]
    return {"skill_id": body.skill_id, "action": body.action, "source_id": source.id,
            "source_name": source.original_path.replace("\\", "/").rsplit("/", 1)[-1], "steps": steps,
            "draft_count": body.top_n if body.action == "prepare_drafts" else 0,
            "resource": "GPU/CPU local", "external_api_cost": 0,
            "note": ("Uses the resumable local queue and saved edit preferences. It creates draft clips only, runs the available "
                     "campaign checks, and stops for your approval. It never publishes." if body.action == "prepare_drafts" else
                     "Uses the existing resumable job queue. Heavy work waits for the configured RAM/GPU budget.")}


@router.post("/operator/tasks/preview")
def preview_task(body: TaskIn, s: Session = Depends(get_session, scope="function")):
    source = s.get(SourceVideo, body.source_id)
    if source is None:
        raise not_found("source", body.source_id)
    if body.action in ("analyze_source", "prepare_drafts") and not Path(source.original_path).is_file():
        raise ApiError(409, "source_missing", "the original video is no longer available at its registered path")
    if body.action == "discover_candidates" and not s.query(Transcript).filter_by(source_id=source.id).first():
        raise ApiError(409, "transcript_required", "analyze the source first so candidate discovery has a transcript")
    if body.action == "prepare_drafts":
        _block_blind_evaluation(s, source.id)
    return _task_plan(body, source)


@router.post("/operator/tasks", status_code=202)
def start_task(body: TaskIn, s: Session = Depends(get_session, scope="function")):
    source = s.get(SourceVideo, body.source_id)
    if source is None:
        raise not_found("source", body.source_id)
    if body.action in ("analyze_source", "prepare_drafts") and not Path(source.original_path).is_file():
        raise ApiError(409, "source_missing", "the original video is no longer available at its registered path")
    if body.action == "discover_candidates" and not s.query(Transcript).filter_by(source_id=source.id).first():
        raise ApiError(409, "transcript_required", "analyze the source first so candidate discovery has a transcript")
    if not body.confirmed:
        raise ApiError(409, "confirmation_required", "review the task preview and set confirmed=true to start it")
    if body.action == "prepare_drafts":
        _block_blind_evaluation(s, source.id)
        active = (s.query(Job).filter_by(type="prepare_drafts", target_id=source.id)
                  .filter(Job.status.in_(("queued", "running", "waiting"))).order_by(Job.created_at.desc()).first())
        if active:
            return {"job_id": active.id, "reused": True, "plan": _task_plan(body, source)}
        blocking = (s.query(Job).filter(Job.type.in_(("analyze", "discover")), Job.target_id == source.id)
                    .filter(Job.status.in_(("queued", "running", "waiting"))).first())
        if blocking:
            raise ApiError(409, "source_job_active", "wait for the active analysis or discovery job before preparing drafts")
        project = s.get(Project, source.project_id)
        rules = project.campaign_rules or {}
        campaign = CampaignHints(keywords=rules.get("required_phrases", [])).model_dump()
        params = {"top_n": body.top_n, "profile": "default", "campaign": campaign}
        job_id = JobRunner.enqueue("prepare_drafts", source.id, params=params, resource="gpu")
        return {"job_id": job_id, "reused": False, "plan": _task_plan(body, source)}
    job_type = "analyze" if body.action == "analyze_source" else "discover"
    active = (s.query(Job).filter_by(type=job_type, target_id=source.id)
              .filter(Job.status.in_(("queued", "running", "waiting"))).order_by(Job.created_at.desc()).first())
    if active:
        return {"job_id": active.id, "reused": True, "plan": _task_plan(body, source)}
    job_id = JobRunner.enqueue(job_type, source.id, resource="gpu" if job_type == "analyze" else "cpu")
    return {"job_id": job_id, "reused": False, "plan": _task_plan(body, source)}

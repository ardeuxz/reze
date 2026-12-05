"""Autopilot: paste a link (or drop a file) -> niche-aware, ready-to-post clips. One owner action starts it.

It chains the existing resumable jobs (fetch_link -> prepare_drafts -> renders), so RAM limits, the heavy-task lock,
the audit trail and the campaign compliance gate all still apply. Nothing is published anywhere.
"""
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.api.clips import exportable, logo_conflict
from app.api.errors import ApiError, not_found
from app.db.audit import snapshot
from app.db.models import Candidate, Clip, ClipRevision, EvaluationSession, Job, Project, Render, SourceVideo
from app.db.session import get_session
from app.jobs.runner import ACTIVE, JobRunner
from app.operator.source_links import _validate_url, display_name, is_direct_file
from app.schemas.media import CampaignHints, LanguageMode
from engines.intelligence.niche import NICHES

router = APIRouter(prefix="/api/v1")
AUTOPILOT_PROJECT = "Autopilot"
STAGES = {"download": "Downloading video", "probe": "Reading video", "audio": "Extracting audio",
          "proxy": "Preparing preview", "transcribe": "Transcribing speech", "discover": "Finding viral moments",
          "prepare_drafts": "Editing clips"}


def _autopilot_project(s: Session) -> Project:
    p = s.query(Project).filter_by(name=AUTOPILOT_PROJECT, status="active").order_by(Project.created_at).first()
    if p is None:
        p = Project(name=AUTOPILOT_PROJECT, platform_target="tiktok")
        s.add(p)
        s.flush()
    return p


@router.post("/autopilot/project")
def autopilot_project(s: Session = Depends(get_session, scope="function")):
    """Where dropped files go before Autopilot starts (the upload endpoint needs a project)."""
    return snapshot(_autopilot_project(s))


class AutopilotIn(BaseModel):
    url: str | None = Field(default=None, max_length=2000)
    source_id: str | None = Field(default=None, max_length=36)
    project_id: str | None = Field(default=None, max_length=36)
    clips: int = Field(default=5, ge=1, le=10)
    niche: str = "auto"
    quality: str = Field(default="final", pattern="^(final|draft)$")
    language_mode: LanguageMode = "auto"
    # fill: crop to full vertical; fit: keep the original frame centred on a blurred fill
    framing: str = Field(default="fill", pattern="^(fill|fit)$")
    background: str = Field(default="blur", pattern="^(blur|black|white)$")  # fit only

    @field_validator("niche")
    @classmethod
    def known_niche(cls, v: str) -> str:
        if v != "auto" and v not in NICHES:
            raise ValueError(f"niche must be auto or one of {', '.join(NICHES)}")
        return v

    @model_validator(mode="after")
    def one_input(self):
        if bool(self.url and self.url.strip()) == bool(self.source_id):
            raise ValueError("give either a video link or an imported video, not both")
        return self


def _params(body: AutopilotIn, project: Project) -> dict:
    rules = project.campaign_rules or {}
    return {"top_n": body.clips, "profile": "default", "niche": None if body.niche == "auto" else body.niche,
            "kind": body.quality, "auto_approve": body.quality == "final", "framing": body.framing, "background": body.background,
            "campaign": CampaignHints(keywords=rules.get("required_phrases", [])).model_dump()}


@router.post("/autopilot", status_code=202)
def start_autopilot(body: AutopilotIn, s: Session = Depends(get_session, scope="function")):
    if body.url:
        url = body.url.strip()
        try:
            if not is_direct_file(url):
                _validate_url(url)
        except ValueError as exc:
            raise ApiError(400, "invalid_link", str(exc)) from exc
        project = s.get(Project, body.project_id) if body.project_id else _autopilot_project(s)
        if project is None:
            raise not_found("project", body.project_id)
        s.commit()  # the runner reads the project from its own session
        same = next((j for j in s.query(Job).filter(Job.type == "fetch_link", Job.status.in_(ACTIVE))
                     if (j.params or {}).get("url") == url), None)
        if same:  # double submit or a pasted link that's already running
            return {"job_id": same.id, "stage": same.step or "download", "reused": True}
        job_id = JobRunner.enqueue("fetch_link", project.id, resource="cpu",
                                   params={**_params(body, project), "url": url, "language_mode": body.language_mode})
        return {"job_id": job_id, "stage": "download"}
    src = s.get(SourceVideo, body.source_id)
    if src is None:
        raise not_found("source", body.source_id)
    if not Path(src.original_path).is_file():
        raise ApiError(409, "source_missing", "the original video is no longer at its saved location")
    if any(src.id in (e.source_ids or []) for e in
           s.query(EvaluationSession).filter(EvaluationSession.picks_locked_at.is_(None))):
        raise ApiError(423, "blind_protocol", "lock your evaluation picks before Reze clips this video")
    active = s.query(Job).filter(Job.target_id == src.id, Job.status.in_(ACTIVE)).first()
    if active:
        if active.type == "prepare_drafts":
            return {"job_id": active.id, "stage": active.step, "reused": True}
        raise ApiError(409, "source_job_active", "this video is already being processed; wait for it to finish")
    project = s.get(Project, src.project_id)
    job_id = JobRunner.enqueue("prepare_drafts", src.id, params=_params(body, project), resource="gpu")
    return {"job_id": job_id, "stage": "probe"}


def _stage(job: Job) -> str:
    if job.status == "waiting":
        return job.waiting_reason or "Waiting for free RAM"
    step = job.step or ""
    if step.startswith("draft_render_"):
        return f"Rendering clip {step.rsplit('_', 1)[-1]}"
    return STAGES.get(step, "Queued" if job.status == "queued" else step or job.status)


def _best_render(s: Session, clip: Clip, fallback: Render | None) -> Render | None:
    """What the card shows: the newest final of the current revision (after Approve -> 1080p), else its newest
    draft (a re-render after a fix), else the render the run made."""
    for kind in ("final", "draft"):
        r = (s.query(Render).filter_by(clip_id=clip.id, clip_revision_id=clip.current_revision_id, kind=kind)
             .order_by(Render.created_at.desc()).first())
        if r:
            return r
    return fallback


def _clip_rows(s: Session, job: Job) -> list[dict]:
    rows = []
    for c in (job.result or {}).get("clips", []):
        clip, cand = s.get(Clip, c["clip_id"]), s.get(Candidate, c["candidate_id"])
        if not (clip and cand) or cand.status == "rejected":  # rejected later by the owner: not a result any more
            continue
        r = _best_render(s, clip, s.get(Render, c["render_id"]))
        rev = s.get(ClipRevision, clip.current_revision_id) or s.get(ClipRevision, c["revision_id"])
        if not (r and rev):
            continue
        edl = rev.edit_decisions
        done = r.status == "done"
        ok = exportable(s, clip, r)
        rows.append({"clip_id": c["clip_id"], "render_id": r.id, "kind": r.kind, "status": r.status,
                     "error": r.error, "hook": rev.hook_text, "topic": cand.topic, "score": cand.score_total,
                     "why": cand.selection_rationale, "start_s": edl["start_s"], "end_s": edl["end_s"],
                     "duration_s": round(edl["end_s"] - edl["start_s"], 1), "approved": cand.status == "accepted",
                     "warnings": [k for k, v in (r.checks or {}).items() if not v.get("ok")],
                     "exportable": ok, "needs_approval": done and not ok,
                     "file_url": f"/api/v1/renders/{r.id}/file" if done else None,
                     "export_url": f"/api/v1/renders/{r.id}/export" if ok else None})
    return sorted(rows, key=lambda x: -(x["score"] or 0))


@router.get("/autopilot/runs")
def autopilot_runs(limit: int = Query(20, ge=1, le=100), s: Session = Depends(get_session, scope="function")):
    jobs = (s.query(Job).filter(Job.type.in_(("fetch_link", "prepare_drafts")))
            .order_by(Job.created_at.desc()).limit(limit * 2).all())
    fetched = {j.result["next_job_id"]: j for j in jobs if j.type == "fetch_link" and (j.result or {}).get("next_job_id")}
    runs = []
    for j in jobs:
        if j.type == "fetch_link" and (j.result or {}).get("next_job_id") in {x.id for x in jobs}:
            continue  # shown through the clip job it started
        fetch = fetched.get(j.id) if j.type == "prepare_drafts" else j
        src = s.get(SourceVideo, j.target_id) if j.type == "prepare_drafts" else None
        title = (fetch.result or {}).get("title") if fetch and fetch.result else None
        if not title and src:
            title = display_name(src.original_path)
        niche = src.suggested_category if src else None
        # A finished clip job is "done" only if it made clips; a pasted link that failed never made one.
        project = s.get(Project, src.project_id) if src else None
        rules = (project.campaign_rules or {}) if project else {}
        runs.append({"campaign": project.name if project and rules.get("manual_checks") else None,
                     "campaign_checks": rules.get("manual_checks", []), "logo_conflict": logo_conflict(rules),
                     "id": j.id, "type": j.type, "status": j.status, "stage": _stage(j), "progress": j.progress,
                     "error": j.error, "created_at": (fetch or j).created_at, "title": title or "Pasted link",
                     "url": (fetch.params or {}).get("url") if fetch else None, "source_id": src.id if src else None,
                     "niche": niche, "niche_label": NICHES[niche]["label"] if niche in NICHES else None,
                     "message": (j.result or {}).get("message"), "clips": _clip_rows(s, j) if src else []})
        if len(runs) >= limit:
            break
    return runs


@router.get("/autopilot/niches")
def niches():
    return [{"id": k, "label": v["label"], "style": v["style"], "lengths": v["lengths"]} for k, v in NICHES.items()]

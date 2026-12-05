"""Desktop UI support endpoints: health, dashboard, project management and history, system metrics, logs."""
import os
import re
from collections import deque
from typing import Literal

import psutil
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.errors import ApiError, not_found
from app.core.config import get_settings
from app.core.gpu import gpu_stats
from app.db.audit import snapshot
from app.db.models import (Candidate, DecisionEvent, HookOption, Job, Project, Render, SourceVideo, Transcript)
from app.db.session import get_session

router = APIRouter(prefix="/api/v1")


def _name(path: str | None) -> str | None:
    return re.split(r"[\\/]", path)[-1] if path else None


def job_source_names(s: Session, jobs) -> dict[str, str]:
    """target_id -> source file name for any job: analyze/discover target a source, render jobs target a render."""
    from app.db.models import Clip, Render
    ids = {j.target_id for j in jobs}
    renders = {r.id: r.clip_id for r in s.query(Render).filter(Render.id.in_(ids))}
    clip_src = {c.id: c.source_id for c in s.query(Clip).filter(Clip.id.in_(set(renders.values())))}
    via = {rid: clip_src.get(cid) for rid, cid in renders.items()}
    src_ids = (ids - set(renders)) | {v for v in via.values() if v}
    names = {x.id: _name(x.original_path) for x in s.query(SourceVideo).filter(SourceVideo.id.in_(src_ids))}
    return {t: names[via.get(t, t)] for t in ids if via.get(t, t) in names}


@router.get("/system/health")
def health():
    return {"ok": True, "pid": os.getpid(), "version": "0.1.0",
            "features": {"browser_video_upload": True, "campaign_brief_and_link_downloads": True,
                         "campaign_brief_pdf_layout_extraction": True,
                         "dashboard_approval_pipeline": True, "local_operator_chat": True}}


# ---------------- dashboard ----------------

def _describe_events(s: Session, events: list[DecisionEvent]) -> list[dict]:
    """Attach the source file name and project to each event, so activity reads like 'accepted candidate in X'."""
    cand_ids = {e.entity_id for e in events if e.entity_type == "candidates"}
    hook_ids = {e.entity_id for e in events if e.entity_type == "hook_options"}
    hook_to_cand = {h.id: h.candidate_id for h in s.query(HookOption).filter(HookOption.id.in_(hook_ids))}
    cand_to_src = {c.id: c.source_id for c in
                   s.query(Candidate).filter(Candidate.id.in_(cand_ids | set(hook_to_cand.values())))}
    tr_ids = {e.entity_id for e in events if e.entity_type == "transcripts"}
    tr_to_src = {t.id: t.source_id for t in s.query(Transcript).filter(Transcript.id.in_(tr_ids))}
    src_of = {}
    for e in events:
        if e.entity_type == "source_videos":
            src_of[e.id] = e.entity_id
        elif e.entity_type == "candidates":
            src_of[e.id] = cand_to_src.get(e.entity_id)
        elif e.entity_type == "hook_options":
            src_of[e.id] = cand_to_src.get(hook_to_cand.get(e.entity_id))
        elif e.entity_type == "transcripts":
            src_of[e.id] = tr_to_src.get(e.entity_id)
    srcs = {x.id: x for x in s.query(SourceVideo).filter(SourceVideo.id.in_({v for v in src_of.values() if v}))}
    projects = {p.id: p.name for p in s.query(Project).filter(Project.id.in_({x.project_id for x in srcs.values()}))}
    out = []
    for e in events:
        src = srcs.get(src_of.get(e.id))
        d = snapshot(e)
        d["changed"] = sorted(k for k in (e.after or {}) if k != "updated_at") if e.event_type != "created" else []
        d["source_id"] = src.id if src else None
        d["source_name"] = _name(src.original_path) if src else None
        d["project_id"] = src.project_id if src else None
        d["project_name"] = projects.get(src.project_id) if src else None
        out.append(d)
    return out


# People-level activity: your decisions, AI actions, and source milestones; not every machine-created row
# (a discovery run creates dozens of candidate and hook rows). The full record stays in decision_events.
PEOPLE_LEVEL = DecisionEvent.actor.in_(("human", "ai")) | (
    (DecisionEvent.entity_type == "source_videos")
    & DecisionEvent.event_type.in_(("registered", "transcribed", "discovered")))


@router.get("/dashboard")
def dashboard(s: Session = Depends(get_session, scope="function")):
    live = Candidate.status != "superseded"
    active_projects = s.query(Project).filter(Project.status != "archived")
    recent = (s.query(DecisionEvent).filter(PEOPLE_LEVEL)
              .order_by(DecisionEvent.created_at.desc(), DecisionEvent.id.desc()).limit(15).all())
    active_jobs = (s.query(Job).filter(Job.status.in_(("queued", "running", "waiting")))
                   .order_by(Job.priority.desc(), Job.created_at).all())
    src_names = job_source_names(s, active_jobs)
    recent_projects = active_projects.order_by(Project.created_at.desc()).limit(6).all()
    pending = (s.query(Candidate, SourceVideo, Project)
               .join(SourceVideo, Candidate.source_id == SourceVideo.id)
               .join(Project, Candidate.project_id == Project.id)
               .filter(Candidate.status == "proposed", Project.status != "archived")
               .order_by(Candidate.score_total.desc(), Candidate.created_at.desc()).limit(8).all())
    return {
        "counts": {
            "projects": active_projects.count(),
            "sources": s.query(SourceVideo).count(),
            "candidates": s.query(Candidate).filter(live).count(),
            "accepted": s.query(Candidate).filter(Candidate.status == "accepted").count(),
            "pending_approval": s.query(Candidate).join(Project, Candidate.project_id == Project.id)
                .filter(Candidate.status == "proposed", Project.status != "archived").count(),
            "reviewed": s.query(Candidate).filter(Candidate.status.in_(("accepted", "modified", "rejected"))).count(),
            "exports": len({f.name[5:41] for f in (get_settings().data_dir / "exports").glob("reze-*.zip")}),  # renders actually exported
        },
        "unavailable": {},
        "recent_projects": [_project_summary(s, p) for p in recent_projects],
        "active_jobs": [{**snapshot(j), "source_name": src_names.get(j.target_id)} for j in active_jobs],
        "recent_activity": _describe_events(s, recent),
        "pending_approvals": [{"id": c.id, "project_id": p.id, "project_name": p.name,
                               "source_id": src.id, "source_name": _name(src.original_path),
                               "rank": c.rank, "score": c.score_total, "topic": c.topic,
                               "start_s": c.start_s, "end_s": c.end_s}
                              for c, src, p in pending],
    }


# ---------------- projects ----------------

def _project_summary(s: Session, p: Project) -> dict:
    d = snapshot(p)
    src_ids = [x.id for x in s.query(SourceVideo.id).filter_by(project_id=p.id)]
    d["source_count"] = len(src_ids)
    d["candidate_count"] = s.query(Candidate).filter(Candidate.project_id == p.id,
                                                     Candidate.status != "superseded").count()
    d["accepted_count"] = s.query(Candidate).filter_by(project_id=p.id, status="accepted").count()
    d["active_jobs"] = s.query(Job).filter(Job.target_id.in_(src_ids),
                                           Job.status.in_(("queued", "running", "waiting"))).count() if src_ids else 0
    last = s.query(func.max(Candidate.updated_at)).filter(Candidate.project_id == p.id).scalar()
    d["last_activity_at"] = max(filter(None, [last, p.created_at]))
    return d


@router.get("/workspace/projects")
def list_projects_summary(include_archived: bool = False, q: str | None = None,
                          limit: int = Query(50, le=200), offset: int = 0, s: Session = Depends(get_session, scope="function")):
    query = s.query(Project)
    if not include_archived:
        query = query.filter(Project.status != "archived")
    if q:
        query = query.filter(Project.name.ilike(f"%{q}%"))
    total = query.count()
    rows = query.order_by(Project.created_at.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": [_project_summary(s, p) for p in rows]}


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["active", "archived"] | None = None


@router.patch("/projects/{pid}")
def patch_project(pid: str, body: ProjectPatch, s: Session = Depends(get_session, scope="function")):
    p = s.get(Project, pid)
    if p is None:
        raise not_found("project", pid)
    if body.name is not None:
        p.name = body.name.strip()
    if body.status is not None:
        p.status = body.status  # archive hides the project; nothing is deleted, source files are never touched
    return _project_summary(s, p)


@router.get("/projects/{pid}/history")
def project_history(pid: str, limit: int = Query(100, le=500), full: bool = False,
                    s: Session = Depends(get_session, scope="function")):
    if s.get(Project, pid) is None:
        raise not_found("project", pid)
    src_ids = [x.id for x in s.query(SourceVideo.id).filter_by(project_id=pid)]
    cand_ids = [x.id for x in s.query(Candidate.id).filter_by(project_id=pid)]
    hook_ids = [x.id for x in s.query(HookOption.id).filter(HookOption.candidate_id.in_(cand_ids))] if cand_ids else []
    tr_ids = [x.id for x in s.query(Transcript.id).filter(Transcript.source_id.in_(src_ids))] if src_ids else []
    q = s.query(DecisionEvent).filter(DecisionEvent.entity_id.in_([pid] + src_ids + cand_ids + hook_ids + tr_ids))
    if not full:
        q = q.filter(PEOPLE_LEVEL)
    events = q.order_by(DecisionEvent.created_at.desc(), DecisionEvent.id.desc()).limit(limit).all()
    from app.db.models import Clip, Render
    clip_ids = [c.id for c in s.query(Clip.id).filter_by(project_id=pid)]
    render_ids = [r.id for r in s.query(Render.id).filter(Render.clip_id.in_(clip_ids))] if clip_ids else []
    targets = src_ids + render_ids  # render jobs belong to the project too
    jobs = (s.query(Job).filter(Job.target_id.in_(targets)).order_by(Job.created_at.desc()).limit(limit).all()
            if targets else [])
    names = job_source_names(s, jobs)
    return {"events": _describe_events(s, events),
            "jobs": [{**snapshot(j), "source_name": names.get(j.target_id)} for j in jobs]}


# ---------------- system monitoring ----------------

@router.get("/system/metrics")
def system_metrics():
    vm = psutil.virtual_memory()
    me = psutil.Process()
    try:
        backend_rss = sum(p.memory_info().rss for p in [me] + me.children(recursive=True)) / 1024**2
    except psutil.Error:
        backend_rss = None
    return {
        "cpu_pct": psutil.cpu_percent(interval=0.2),
        "ram": {"total_gb": round(vm.total / 1024**3, 1), "used_gb": round((vm.total - vm.available) / 1024**3, 2),
                "free_gb": round(vm.available / 1024**3, 2), "pct": vm.percent},
        "backend_ram_mb": round(backend_rss, 1) if backend_rss else None,
        "gpu": gpu_stats(),
    }


_TOKEN = re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_\-]{8,}")
_KEYVAL = re.compile(r"(?i)\b(api[_-]?key|token|secret|password|authorization)(\s*[=:]\s*)(\S+)")


def redact(line: str) -> str:
    """Logs never show secrets in the UI, even if a library logged one."""
    line = _TOKEN.sub("[redacted]", line)
    return _KEYVAL.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", line)


@router.get("/system/logs")
def system_logs(tail: int = Query(200, ge=1, le=2000)):
    path = get_settings().data_dir / "logs" / "backend.log"
    if not path.is_file():
        raise ApiError(404, "no_log", "no log file yet (it is created when the backend runs through the launcher)")
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = deque(f, maxlen=tail)
    return {"path": str(path), "lines": [redact(l.rstrip("\n")) for l in lines]}

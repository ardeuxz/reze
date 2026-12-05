"""Mascot art slots and companion preferences.

Art: assets/mascot/custom/<pose>.png overrides assets/mascot/default/<pose>.png (see assets/mascot/README.md).
Companion preferences live in data/companion.json, shared with the companion window process.
"""
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.errors import ApiError
from app.core.config import REPO_ROOT, get_settings

router = APIRouter(prefix="/api/v1")
ART = REPO_ROOT / "assets" / "mascot"
POSES = ("icon", "peek", "waiting", "importing", "running", "thinking", "editing", "writing", "rendering", "paused",
         "done", "error")
# Status dot colours for the companion (restrained; owner's colour system).
STATE_COLORS = {"waiting": "#8b8794", "importing": "#3fb6a8", "running": "#5b9cf0", "thinking": "#a68cf0",
                "editing": "#e8914a", "writing": "#4cc6dc", "rendering": "#e2b341", "paused": "#6b6775",
                "error": "#e0645c", "done": "#6fbf73"}
ACTIVE_STATES = {"importing", "running", "thinking", "editing", "writing", "rendering"}


def art_path(pose: str) -> Path:
    for folder in ("custom", "default"):
        p = ART / folder / f"{pose}.png"
        if p.is_file():
            return p
    raise FileNotFoundError(pose)


@router.get("/mascot/{pose}.png")
def mascot(pose: str):
    if pose not in POSES:
        raise ApiError(404, "not_found", f"unknown mascot pose {pose!r}")
    try:
        p = art_path(pose)
    except FileNotFoundError:
        raise ApiError(404, "no_art", f"no art for {pose}: run scripts/make-placeholder-mascot.ps1")
    # Short cache so swapping a file in custom/ shows up on the next refresh.
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "max-age=30"})


@router.get("/mascot")
def mascot_info():
    return {p: ("custom" if (ART / "custom" / f"{p}.png").is_file() else "default") for p in POSES}


class CompanionPrefs(BaseModel):
    visible: bool = True                      # hidden only by an explicit user action
    collapsed: bool = False
    x: int | None = None                      # None: default corner
    y: int | None = None
    corner: Literal["top-left", "top-right", "bottom-left", "bottom-right"] = "top-left"
    show_when: Literal["working", "always"] = "working"
    done_seconds: int = Field(default=6, ge=0, le=120)


def prefs_path() -> Path:
    return get_settings().data_dir / "companion.json"


def load_prefs() -> CompanionPrefs:
    p = prefs_path()
    try:
        return CompanionPrefs.model_validate_json(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return CompanionPrefs()


def save_prefs(prefs: CompanionPrefs) -> None:
    p = prefs_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(prefs.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(p)


@router.get("/companion")
def get_companion():
    return load_prefs()


# ---------- what the mascot is doing right now ----------

# Real job step -> mascot state. Render and edit steps arrive with Week 2 and map to rendering/editing.
STEP_LINES = {
    "probe": ("importing", "Taking a look at {f}…"),
    "audio": ("importing", "Pulling the audio out of {f}…"),
    "proxy": ("running", "Making a quick preview of {f}…"),
    "transcribe": ("writing", "Writing down every word of {f}…"),
    "discover": ("thinking", "Hunting for the good bits in {f}…"),
    "render": ("rendering", "Rendering {f}…"),
    "edit": ("editing", "Cutting {f} together…"),
}


def _age_s(iso: str | None) -> float:
    from datetime import datetime, timezone
    if not iso:
        return 1e9
    return (datetime.now(timezone.utc) - datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds()


@router.get("/companion/status")
def companion_status():
    """Pose, status-dot colour, title and line for the mascot, derived only from real job state."""
    st = _status()
    st["color"] = STATE_COLORS.get(st["state"], STATE_COLORS["waiting"])
    st["active"] = st["state"] in ACTIVE_STATES  # the companion pulses its dot only while something is happening
    return st


def _status() -> dict:
    """Progress is null unless measured."""
    from app.db.models import Candidate, Job
    from app.db.session import session_scope
    prefs = load_prefs()
    with session_scope() as s:
        active = (s.query(Job).filter(Job.status.in_(("queued", "running", "waiting")))
                  .order_by(Job.priority.desc(), Job.created_at).all())
        recent = s.query(Job).filter(Job.status.in_(("done", "failed"))).order_by(Job.finished_at.desc()).first()
        from app.api.workspace import job_source_names
        names = job_source_names(s, active + ([recent] if recent else []))
        running = next((j for j in active if j.status == "running"), None)
        waiting = next((j for j in active if j.status == "waiting"), None)
        queued = sum(1 for j in active if j.status == "queued")
        if running and running.step in STEP_LINES:
            pose, line = STEP_LINES[running.step]
            more = f" ({len(active) - 1} more after this)" if len(active) > 1 else ""
            return {"state": pose, "busy": True, "title": "Reze is working…",
                    "line": line.format(f=names.get(running.target_id, "your video")) + more,
                    "progress": running.progress, "job_id": running.id}
        if running:
            return {"state": "running", "busy": True, "title": "Reze is working…",
                    "line": f"Getting {names.get(running.target_id, 'your video')} ready…", "progress": None,
                    "job_id": running.id}
        if waiting:
            return {"state": "paused", "busy": True, "title": "Reze is paused…",
                    "line": "Need a little more free RAM. Closing a heavy app lets me carry on.",
                    "detail": waiting.waiting_reason, "progress": None, "job_id": waiting.id}
        if queued:
            return {"state": "waiting", "busy": True, "title": "Reze is lining things up…",
                    "line": f"{queued} video{'s' if queued > 1 else ''} in the queue.", "progress": None}
        if recent and recent.status == "failed" and _age_s(recent.finished_at) < 60:
            return {"state": "error", "busy": False, "title": "Hmm, that didn't work",
                    "line": f"{names.get(recent.target_id, 'A video')} hit a problem. Details are in Activity.",
                    "progress": None, "job_id": recent.id}
        if recent and recent.status == "done" and _age_s(recent.finished_at) < max(prefs.done_seconds, 1):
            name = names.get(recent.target_id, "your video")
            if recent.type == "render":  # a render targets a render, not a video with candidates
                line = f"Your clip from {name} is rendered and ready."
            else:
                n = s.query(Candidate).filter(Candidate.source_id == recent.target_id,
                                              Candidate.status != "superseded").count()
                line = f"{n} clip moments ready in {name}. I have favourites."
            return {"state": "done", "busy": False, "title": "Done!", "line": line, "progress": 1.0,
                    "job_id": recent.id}
    return {"state": "waiting", "busy": False, "title": "Reze", "line": "All quiet. Drop in a video when you're ready.",
            "progress": None}


class CompanionPatch(BaseModel):
    visible: bool | None = None
    collapsed: bool | None = None
    corner: Literal["top-left", "top-right", "bottom-left", "bottom-right"] | None = None
    show_when: Literal["working", "always"] | None = None
    reset_position: bool = False


@router.patch("/companion")
def patch_companion(body: CompanionPatch):
    prefs = load_prefs()
    data = prefs.model_dump()
    data.update(body.model_dump(exclude_none=True, exclude={"reset_position"}))
    if body.reset_position or body.corner:
        data["x"] = data["y"] = None  # snap to the chosen corner
    new = CompanionPrefs.model_validate(data)
    save_prefs(new)
    return new

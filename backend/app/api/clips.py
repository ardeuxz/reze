"""Clips: candidate -> clip with immutable revisions -> renders (plan sections 6 and 8, R2.2)."""
import hashlib
import json
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy.orm import Session

from app.api.errors import ApiError, not_found
from app.core.config import get_settings
from app.core.storage import LocalStorage
from app.db import audit
from app.db.audit import snapshot
from app.db.models import (Candidate, Clip, ClipRevision, ComplianceReview, HookOption, Job, Project, Render,
                           SourceVideo, Transcript)
from app.db.session import get_session
from app.jobs.runner import JobRunner
from app.operator.preferences import load_preferences
from app.operator.campaign_brief import MAX_BRIEF_BYTES, analyze_brief, extract_text
from app.schemas.clips import EditDecisionList
from app.schemas.media import TranscriptDoc
from engines.editing.captions import chunk_words

router = APIRouter(prefix="/api/v1")
RULE_KEYS = ("required_phrases", "prohibited_phrases", "manual_checks")  # any of these needs a human check
RENDER_VERSION = 8  # bump when render settings change, so cached renders are not reused (8: masked swearing)


def render_hash(revision_id: str, kind: str, rules: dict) -> str:
    """Same revision, kind, renderer and campaign logo: the render can be reused."""
    return audit.config_hash({"rev": revision_id, "kind": kind, "v": RENDER_VERSION, "logo": rules.get("logo")})


def _get(s: Session, model, ident: str, what: str):
    obj = s.get(model, ident)
    if obj is None:
        raise not_found(what, ident)
    return obj


def _render_out(s: Session, r: Render) -> dict:
    d = snapshot(r)
    job = s.get(Job, r.job_id) if r.job_id else None
    if job and r.status == "queued":  # live state comes from the job until the check step records the result
        d["status"] = {"failed": "failed", "cancelled": "cancelled"}.get(job.status, job.status)
        d["error"] = d["error"] or job.error
        d["job"] = {"status": job.status, "step": job.step, "progress": job.progress,
                    "waiting_reason": job.waiting_reason}
    return d


def exportable(s: Session, clip: Clip, r: Render) -> bool:
    """Would the export pack (and, for finals, the MP4) be served right now? Same gates as the endpoints."""
    if r.status != "done" or not r.path:
        return False
    try:
        (_require_final_approval if r.kind == "final" else _require_compliance)(s, clip, r.clip_revision_id)
        return True
    except ApiError:
        return False


def _clip_out(s: Session, c: Clip) -> dict:
    d = snapshot(c)
    project = s.get(Project, c.project_id)
    source = s.get(SourceVideo, c.source_id)
    d["project_name"] = project.name if project else "Project"
    d["source_name"] = Path(source.original_path).name if source else "Source video"
    candidate = s.get(Candidate, c.candidate_id)
    d["clip_title"] = f"{d['project_name']} · {candidate.topic or 'clip'}" if candidate else d["project_name"]
    d["candidate_status"] = candidate.status if candidate else None
    revs = s.query(ClipRevision).filter_by(clip_id=c.id).order_by(ClipRevision.revision_no).all()
    d["revisions"] = [snapshot(r) for r in revs]
    d["current_revision"] = next((snapshot(r) for r in revs if r.id == c.current_revision_id), None)
    d["renders"] = [{**_render_out(s, r), "exportable": exportable(s, c, r)} for r in
                    s.query(Render).filter_by(clip_id=c.id).order_by(Render.created_at.desc())]
    d["compliance"] = _latest_compliance(s, c.id, c.current_revision_id)
    return d


def _latest_compliance(s: Session, clip_id: str, revision_id: str | None) -> dict | None:
    if not revision_id:
        return None
    row = (s.query(ComplianceReview).filter_by(clip_id=clip_id, clip_revision_id=revision_id)
           .order_by(ComplianceReview.created_at.desc(), ComplianceReview.id.desc()).first())
    return snapshot(row) if row else None


def _new_revision(s: Session, clip: Clip, edl: EditDecisionList, hook_text: str | None, hook_source: str | None,
                  actor: str, note: str | None) -> ClipRevision:
    src = s.get(SourceVideo, edl.source_id)
    if src.duration_s and edl.end_s > src.duration_s + 0.01:
        raise ApiError(400, "invalid_times", f"end is past the source duration ({src.duration_s:.2f} s)")
    last = s.query(ClipRevision).filter_by(clip_id=clip.id).order_by(ClipRevision.revision_no.desc()).first()
    rev = audit.create(s, ClipRevision(
        clip_id=clip.id, revision_no=(last.revision_no + 1) if last else 1, parent_revision_id=last.id if last else None,
        edit_decisions=edl.model_dump(), hook_text=hook_text, hook_source=hook_source, created_by=actor, note=note),
        actor=actor, reason=note)
    audit.update(s, clip, {"current_revision_id": rev.id}, actor=actor, event_type="revision_set")
    return rev


@router.post("/candidates/{cid}/clip", status_code=201)
def create_clip(cid: str, s: Session = Depends(get_session, scope="function")):
    return _clip_out(s, _make_clip(s, _get(s, Candidate, cid, "candidate")))


def _speech(s: Session, transcript_id: str | None, start: float, end: float) -> str:
    t = s.get(Transcript, transcript_id) if transcript_id else None
    if t is None:
        return ""
    doc = TranscriptDoc.model_validate(LocalStorage(get_settings().data_dir).read_json(t.words_path))
    return " ".join(w.w for w in doc.words if w.e > start and w.s < end)


def _crop_for(framing: str | None, background: str, current: dict | None) -> dict:
    """fit keeps the whole frame on a blurred/black/white fill; fill crops to full vertical."""
    if framing == "fit":
        return {"mode": "fit", "background": background}
    if current and current.get("mode") != "fit":
        return current
    return {"mode": load_preferences().crop_mode}


def _make_clip(s: Session, c: Candidate, framing: str | None = None, background: str = "blur") -> Clip:
    existing = s.query(Clip).filter_by(candidate_id=c.id).first()
    if existing:
        return existing
    from app.jobs.pipelines import pick_hook
    start = c.adjusted_start_s if c.adjusted_start_s is not None else c.start_s
    end = c.adjusted_end_s if c.adjusted_end_s is not None else c.end_s
    # Best-scored first (unscored, e.g. human-written, last); the owner's pick wins, else a hook that follows the
    # campaign rules (hype lines for gaming, the clip's own hooks otherwise).
    hooks = (s.query(HookOption).filter_by(candidate_id=c.id)
             .order_by(HookOption.score.is_(None), HookOption.score.desc(), HookOption.id).all())
    owner = next((h for h in hooks if h.id == c.chosen_hook_id), None)
    project, src = _get(s, Project, c.project_id, "project"), _get(s, SourceVideo, c.source_id, "source")
    rules = project.campaign_rules or {}
    hook = (owner.text, owner.source) if owner else pick_hook(
        [(h.text, h.source) for h in hooks], niche=src.confirmed_category or src.suggested_category, rules=rules,
        subject=project.name if any(rules.get(k) for k in RULE_KEYS) else None,
        speech=_speech(s, c.transcript_id, start, end), used=set(), key=c.id)
    clip = audit.create(s, Clip(project_id=c.project_id, candidate_id=c.id, source_id=c.source_id), actor="human")
    prefs = load_preferences()
    crop = _crop_for(framing, background, None)
    edl = EditDecisionList(source_id=c.source_id, transcript_id=c.transcript_id, start_s=start, end_s=end, crop=crop,
                           captions={"style": prefs.caption_style, "words_per_line": prefs.words_per_line,
                                     "y": prefs.caption_y, "avoid_burned_text": prefs.avoid_burned_text},
                           hook={"style": "title" if crop["mode"] == "fit" else "box"},
                           loudness_lufs=prefs.loudness_lufs)
    _new_revision(s, clip, edl, hook[0] if hook else None, hook[1] if hook else None, "human", "created from candidate")
    return clip


@router.get("/clips/{clip_id}")
def get_clip(clip_id: str, s: Session = Depends(get_session, scope="function")):
    return _clip_out(s, _get(s, Clip, clip_id, "clip"))


@router.get("/projects/{pid}/clips")
def list_clips(pid: str, s: Session = Depends(get_session, scope="function")):
    return [_clip_out(s, c) for c in s.query(Clip).filter_by(project_id=pid).order_by(Clip.created_at.desc())]


class CampaignRulesIn(BaseModel):
    required_phrases: list[str] = Field(default_factory=list, max_length=30)
    prohibited_phrases: list[str] = Field(default_factory=list, max_length=30)
    manual_checks: list[str] = Field(default_factory=list, max_length=30)
    posting_requirements: list[str] = Field(default_factory=list, max_length=30)
    brief_summary: list[str] = Field(default_factory=list, max_length=3)
    brief_filename: str | None = Field(default=None, max_length=255)
    brief_ref: str | None = Field(default=None, max_length=240)

    @model_validator(mode="after")
    def normalize_rules(self):
        for key in ("required_phrases", "prohibited_phrases", "manual_checks", "posting_requirements"):
            cleaned = [item.strip() for item in getattr(self, key) if item.strip()]
            if any(len(item) > 240 for item in cleaned):
                raise ValueError(f"each {key} item must be 240 characters or fewer")
            setattr(self, key, list(dict.fromkeys(cleaned)))
        return self


@router.get("/projects/{pid}/campaign-rules")
def get_campaign_rules(pid: str, s: Session = Depends(get_session, scope="function")):
    return _get(s, Project, pid, "project").campaign_rules or {}


@router.post("/projects/{pid}/campaign-brief/analyze")
async def analyze_campaign_brief(pid: str, request: Request,
                                 filename: str = Query(min_length=1, max_length=255),
                                 s: Session = Depends(get_session, scope="function")):
    _get(s, Project, pid, "project")
    data = await request.body()
    if len(data) > MAX_BRIEF_BYTES:
        raise ApiError(413, "brief_too_large", "Campaign brief files are limited to 15 MiB.")
    safe_name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    try:
        text = extract_text(safe_name, data)
        analyzed = analyze_brief(text)
    except ValueError as exc:
        raise ApiError(400, "brief_unreadable", str(exc)) from exc
    except Exception as exc:
        raise ApiError(400, "brief_unreadable", "Reze could not read this file. Try exporting it as PDF or plain text.") from exc

    safe_stem = re.sub(r'[^\w.-]+', "_", PurePosixPath(safe_name).stem, flags=re.UNICODE)[:100] or "brief"
    brief_ref = f"campaign-briefs/{uuid4().hex}_{safe_stem}.{safe_name.rsplit('.', 1)[-1].lower()}"
    LocalStorage(get_settings().data_dir).write_bytes(f"uploads/{pid}/{brief_ref}", data)
    return {"filename": safe_name, "brief_ref": f"uploads/{pid}/{brief_ref}", **analyzed}


@router.put("/projects/{pid}/campaign-rules")
def set_campaign_rules(pid: str, body: CampaignRulesIn, s: Session = Depends(get_session, scope="function")):
    p = _get(s, Project, pid, "project")
    rules = body.model_dump()
    if not any((body.brief_summary, body.brief_filename, body.brief_ref)):
        rules = {key: rules[key] for key in ("required_phrases", "prohibited_phrases", "manual_checks", "posting_requirements")}
        for key in ("brief_summary", "brief_filename", "brief_ref"):
            if (p.campaign_rules or {}).get(key):
                rules[key] = (p.campaign_rules or {})[key]
    if (p.campaign_rules or {}).get("logo"):  # the logo is set on its own endpoint; saving rules keeps it
        rules["logo"] = p.campaign_rules["logo"]
    audit.update(s, p, {"campaign_rules": rules}, actor="human", event_type="campaign_rules_updated",
                 reason="Project campaign checklist changed")
    return rules


MAX_LOGO_BYTES = 5 * 1024 * 1024
_LOGO_BAN = re.compile(r"\b(no|not|never|cannot|can't|don't|do not|prohibited|banned|without)\b", re.I)


def logo_conflict(rules: dict) -> str | None:
    """A rule line that mentions logos and a negation ("Logos of any kind are not allowed") while a logo is set."""
    if not rules.get("logo"):
        return None
    return next((line for key in ("manual_checks", "prohibited_phrases", "posting_requirements")
                 for line in rules.get(key, []) if re.search(r"\blogos?\b", line, re.I) and _LOGO_BAN.search(line)),
                None)


class LogoPlacementIn(BaseModel):
    corner: Literal["top-left", "top-right"] = "top-right"
    width: float = Field(default=0.18, ge=0.08, le=0.35)  # fraction of the video width
    opacity: float = Field(default=0.9, ge=0.3, le=1.0)


def _save_logo(s: Session, p: Project, logo: dict | None, event: str) -> dict:
    rules = {k: v for k, v in (p.campaign_rules or {}).items() if k != "logo"}
    if logo:
        rules["logo"] = logo
    audit.update(s, p, {"campaign_rules": rules}, actor="human", event_type=event, reason="Campaign logo changed")
    return {"logo": logo, "conflict": logo_conflict(rules)}


@router.post("/projects/{pid}/logo")
async def upload_logo(pid: str, request: Request, s: Session = Depends(get_session, scope="function")):
    """PNG/JPG/WEBP logo, re-encoded to PNG (keeps transparency) and burned into this campaign's renders."""
    import cv2
    import numpy as np
    p = _get(s, Project, pid, "project")
    data = await request.body()
    if len(data) > MAX_LOGO_BYTES:
        raise ApiError(413, "logo_too_large", "Logos are limited to 5 MiB.")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED) if data else None
    if img is None or img.ndim not in (2, 3) or min(img.shape[:2]) < 16 or max(img.shape[:2]) > 4096:
        raise ApiError(400, "logo_unreadable", "Use a PNG, JPG or WEBP logo between 16 and 4096 pixels.")
    if img.ndim == 2 or img.shape[2] != 4:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA if img.ndim == 2 else cv2.COLOR_BGR2BGRA)
    ys, xs = np.nonzero(img[..., 3] > 8)  # trim transparent padding: the size setting is the visible logo's size
    if xs.size:
        img = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    ok, png = cv2.imencode(".png", img)
    if not ok:
        raise ApiError(400, "logo_unreadable", "Reze could not read this logo.")
    ref = f"uploads/{pid}/logos/{uuid4().hex}.png"
    LocalStorage(get_settings().data_dir).write_bytes(ref, png.tobytes())
    old = (p.campaign_rules or {}).get("logo") or {}
    place = LogoPlacementIn(**{k: old[k] for k in ("corner", "width", "opacity") if k in old})
    return _save_logo(s, p, {"ref": ref, "aspect": round(img.shape[0] / img.shape[1], 4), **place.model_dump()},
                      "campaign_logo_uploaded")


@router.get("/projects/{pid}/logo")
def get_logo(pid: str, s: Session = Depends(get_session, scope="function")):
    rules = _get(s, Project, pid, "project").campaign_rules or {}
    return {"logo": rules.get("logo"), "conflict": logo_conflict(rules)}


@router.get("/projects/{pid}/logo/file")
def logo_file(pid: str, s: Session = Depends(get_session, scope="function")):
    logo = (_get(s, Project, pid, "project").campaign_rules or {}).get("logo")
    path = LocalStorage(get_settings().data_dir).abs_path(logo["ref"]) if logo else None
    if not (path and path.is_file()):
        raise ApiError(404, "no_logo", "this campaign has no logo")
    return FileResponse(path, media_type="image/png")


@router.patch("/projects/{pid}/logo")
def place_logo(pid: str, body: LogoPlacementIn, s: Session = Depends(get_session, scope="function")):
    p = _get(s, Project, pid, "project")
    logo = (p.campaign_rules or {}).get("logo")
    if not logo:
        raise ApiError(409, "no_logo", "upload a logo first")
    return _save_logo(s, p, {**logo, **body.model_dump()}, "campaign_logo_moved")


@router.delete("/projects/{pid}/logo")
def remove_logo(pid: str, s: Session = Depends(get_session, scope="function")):
    return _save_logo(s, _get(s, Project, pid, "project"), None, "campaign_logo_removed")


def post_caption(hook_text: str | None, rules: dict) -> str:
    """Ready-to-paste post caption: the hook, then every hashtag the campaign brief requires (only those; Reze does
    not invent hashtags)."""
    tags = [t for line in rules.get("posting_requirements", []) + rules.get("required_phrases", [])
            for t in re.findall(r"#\w+", line)]
    tags = list(dict.fromkeys(tags, None))
    return "\n\n".join(x for x in ((hook_text or "").strip(), " ".join(tags)) if x) + "\n"


def _rules_for_clip(s: Session, clip: Clip) -> dict:
    project = _get(s, Project, clip.project_id, "project")
    return project.campaign_rules or {}


def _compliance_findings(s: Session, clip: Clip, rev: ClipRevision, rules: dict) -> list[dict]:
    edl = EditDecisionList.model_validate(rev.edit_decisions)
    speech = _speech(s, edl.transcript_id, edl.start_s, edl.end_s)
    text = _words_only(f"{speech} {rev.hook_text or ''}")
    findings = []
    for phrase in rules.get("required_phrases", []):
        findings.append({"kind": "required_phrase", "text": phrase, "passed": _words_only(phrase) in text})
    for phrase in rules.get("prohibited_phrases", []):
        findings.append({"kind": "prohibited_phrase", "text": phrase, "passed": _words_only(phrase) not in text})
    for check in rules.get("manual_checks", []):
        findings.append({"kind": "manual_check", "text": check, "passed": None})
    if conflict := logo_conflict(rules):
        findings.append({"kind": "logo_conflict", "passed": False,
                         "text": f"A logo is attached but the brief says: {conflict}. Remove it in the campaign settings."})
    return findings


def _words_only(text: str) -> str:
    """Whole-word form for phrase checks: "ad" must not match "had", and "guaranteed, results" still matches."""
    return f" {' '.join(re.sub(r'[^\w#@]+', ' ', text.casefold()).split())} "


def _rules_hash(rules: dict) -> str:
    # The logo is the owner's own upload and the rendered clip shows it, so changing it doesn't void approvals.
    rules = {k: v for k, v in rules.items() if k != "logo"}
    return hashlib.sha256(json.dumps(rules, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _require_final_approval(s: Session, clip: Clip, revision_id: str) -> None:
    candidate = _get(s, Candidate, clip.candidate_id, "candidate")
    if candidate.status != "accepted":
        raise ApiError(409, "approval_required", "approve the candidate in Review before using a final render")
    _require_compliance(s, clip, revision_id)


def _require_compliance(s: Session, clip: Clip, revision_id: str) -> None:
    """A clip under campaign rules leaves Reze only after a human decision on this revision (CLAUDE.md rule)."""
    rules = _rules_for_clip(s, clip)
    if any(rules.get(k) for k in ("required_phrases", "prohibited_phrases", "manual_checks")):
        review = _latest_compliance(s, clip.id, revision_id)
        current_hash = _rules_hash(rules)
        if (not review or review["status"] != "approved" or
                not any(f.get("kind") == "rules_snapshot" and f.get("hash") == current_hash
                        for f in review["findings"])):
            raise ApiError(409, "compliance_review_required",
                           "run the campaign checks and record a human decision for this clip revision")


@router.post("/clips/{clip_id}/compliance/check", status_code=201)
def check_compliance(clip_id: str, s: Session = Depends(get_session, scope="function")):
    clip = _get(s, Clip, clip_id, "clip")
    rev = _get(s, ClipRevision, clip.current_revision_id, "clip revision")
    rules = _rules_for_clip(s, clip)
    if not any(rules.get(k) for k in ("required_phrases", "prohibited_phrases", "manual_checks")):
        return {"status": "not_required", "findings": []}
    findings = _compliance_findings(s, clip, rev, rules)
    findings.append({"kind": "rules_snapshot", "hash": _rules_hash(rules), "rules": rules})
    row = ComplianceReview(clip_id=clip.id, clip_revision_id=rev.id, status="pending", findings=findings,
                           actor="system", note="Automated exact-phrase checks; human review required")
    s.add(row)
    s.flush()
    return snapshot(row)


class ComplianceDecisionIn(BaseModel):
    decision: Literal["approved", "needs_changes"]
    note: str = Field(min_length=3, max_length=1000)


@router.post("/clips/{clip_id}/compliance/review", status_code=201)
def review_compliance(clip_id: str, body: ComplianceDecisionIn,
                      s: Session = Depends(get_session, scope="function")):
    clip = _get(s, Clip, clip_id, "clip")
    rev = _get(s, ClipRevision, clip.current_revision_id, "clip revision")
    prev = _latest_compliance(s, clip.id, rev.id)
    if not prev or prev["status"] != "pending":
        raise ApiError(409, "check_required", "run the compliance check for this revision before reviewing it")
    row = ComplianceReview(clip_id=clip.id, clip_revision_id=rev.id, status=body.decision,
                           findings=prev["findings"], actor="human", note=body.note.strip())
    s.add(row)
    s.flush()
    return snapshot(row)


class RevisionIn(BaseModel):
    """Only the fields that change; everything else is copied from the current revision."""
    changes: dict = Field(default_factory=dict)  # partial EditDecisionList, e.g. {"captions": {"y": 0.7}}
    hook_text: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=500)


def _merge(base: dict, changes: dict) -> dict:
    out = dict(base)
    for k, v in changes.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


@router.post("/clips/{clip_id}/revisions", status_code=201)
def add_revision(clip_id: str, body: RevisionIn, s: Session = Depends(get_session, scope="function")):
    clip = _get(s, Clip, clip_id, "clip")
    cur = s.get(ClipRevision, clip.current_revision_id)
    if {"source_id", "transcript_id"} & set(body.changes):
        raise ApiError(400, "immutable_field", "source and transcript cannot change on a clip")
    try:
        edl = EditDecisionList.model_validate(_merge(cur.edit_decisions, body.changes))
    except ValidationError as exc:
        e = exc.errors()[0]
        raise ApiError(422, "invalid_edit", f"{'.'.join(map(str, e['loc']))}: {e['msg']}")
    hook = body.hook_text if body.hook_text is not None else cur.hook_text
    if edl.model_dump() == cur.edit_decisions and hook == cur.hook_text:
        raise ApiError(409, "no_change", "nothing changed")
    _new_revision(s, clip, edl, hook, "human" if body.hook_text is not None else cur.hook_source, "human", body.note)
    return _clip_out(s, clip)


class RenderIn(BaseModel):
    kind: Literal["draft", "final"] = "draft"


@router.post("/clips/{clip_id}/render", status_code=202)
def render_clip(clip_id: str, body: RenderIn, s: Session = Depends(get_session, scope="function")):
    clip = _get(s, Clip, clip_id, "clip")
    if body.kind == "final":
        _require_final_approval(s, clip, clip.current_revision_id)
    return _enqueue_render(s, clip, body.kind)


def _enqueue_render(s: Session, clip: Clip, kind: Literal["draft", "final"]) -> dict:
    h = render_hash(clip.current_revision_id, kind, _rules_for_clip(s, clip))
    same = (s.query(Render).filter(Render.settings_hash == h, Render.status.in_(("done", "queued")))
            .order_by(Render.created_at.desc()).first())
    if same and (same.status == "done" or (same.job_id and s.get(Job, same.job_id).status in
                                           ("queued", "running", "waiting"))):
        return {**_render_out(s, same), "cached": same.status == "done"}  # same revision + settings: reuse
    r = Render(clip_id=clip.id, clip_revision_id=clip.current_revision_id, kind=kind, settings_hash=h)
    s.add(r)
    s.flush()
    s.commit()
    r.job_id = JobRunner.enqueue("render", r.id, resource="render")
    return {**_render_out(s, r), "cached": False}


class ApproveAndRenderIn(BaseModel):
    note: str = Field(min_length=3, max_length=1000)
    acknowledged_findings: list[str] = Field(default_factory=list, max_length=60)


@router.post("/clips/{clip_id}/approve-and-render", status_code=202)
def approve_and_render(clip_id: str, body: ApproveAndRenderIn,
                       s: Session = Depends(get_session, scope="function")):
    """One explicit owner action accepts the candidate, records campaign review, and queues the final render."""
    return _approve(s, _get(s, Clip, clip_id, "clip"), body.note, need_draft=True)


class CandidateApproveIn(BaseModel):
    note: str = Field(min_length=3, max_length=1000)
    framing: Literal["fill", "fit"] | None = None  # None keeps the clip's current framing
    background: Literal["blur", "black", "white"] = "blur"


@router.post("/candidates/{cid}/approve-and-render", status_code=202)
def approve_candidate_and_render(cid: str, body: CandidateApproveIn,
                                 s: Session = Depends(get_session, scope="function")):
    """Projects review: approving a moment builds its clip (campaign-aware hook, chosen framing), runs the campaign
    checks, records the owner's approval and queues the ready-to-export 1080p final. The owner saw the moment, the
    hook and the checks in the approve dialog, so no separate draft pass is required here."""
    c = _get(s, Candidate, cid, "candidate")
    if c.status in ("rejected", "superseded"):
        raise ApiError(409, "candidate_not_approvable", "this candidate was rejected or superseded")
    clip = _make_clip(s, c, body.framing, body.background)
    rev = _get(s, ClipRevision, clip.current_revision_id, "clip revision")
    if body.framing:
        d = EditDecisionList.model_validate(rev.edit_decisions).model_dump()
        crop = {**d["crop"], **_crop_for(body.framing, body.background, d["crop"])}
        if crop != d["crop"]:
            d["crop"] = crop
            if crop["mode"] == "fit":
                d["hook"]["style"] = "title"
            rev = _new_revision(s, clip, EditDecisionList.model_validate(d), rev.hook_text, rev.hook_source, "human",
                                "framing chosen at approval")
    rules = _rules_for_clip(s, clip)
    review = _latest_compliance(s, clip.id, rev.id)
    if any(rules.get(k) for k in RULE_KEYS) and not (review and any(
            f.get("kind") == "rules_snapshot" and f.get("hash") == _rules_hash(rules) for f in review["findings"])):
        check_compliance(clip.id, s)
    return {**_approve(s, clip, body.note, need_draft=False), "clip_id": clip.id}


def _approve(s: Session, clip: Clip, note: str, need_draft: bool) -> dict:
    candidate = _get(s, Candidate, clip.candidate_id, "candidate")
    revision_id = clip.current_revision_id
    if candidate.status in ("rejected", "superseded"):
        raise ApiError(409, "candidate_not_approvable", "this candidate was rejected or superseded")
    draft = (s.query(Render).filter_by(clip_id=clip.id, clip_revision_id=revision_id, kind="draft", status="done")
             .order_by(Render.created_at.desc()).first())
    if need_draft and draft is None:
        raise ApiError(409, "draft_required", "render and review a draft of this revision first")

    rules = _rules_for_clip(s, clip)
    has_rules = any(rules.get(key) for key in ("required_phrases", "prohibited_phrases", "manual_checks"))
    current_hash = _rules_hash(rules)
    review = _latest_compliance(s, clip.id, revision_id)
    if has_rules:
        has_snapshot = review and any(f.get("kind") == "rules_snapshot" and f.get("hash") == current_hash
                                      for f in review["findings"])
        if not has_snapshot or review["status"] == "needs_changes":
            raise ApiError(409, "compliance_check_required",
                           "run the campaign checks for this revision and resolve any requested changes first")
        # The owner’s single approve action is the human review gate. Findings remain visible in
        # the review packet, but do not force one checkbox per campaign bullet.

    if candidate.status != "accepted":
        audit.update(s, candidate, {"status": "accepted"}, actor="human", event_type="candidate_approved",
                     reason=note.strip())
    if clip.status != "approved":
        audit.update(s, clip, {"status": "approved"}, actor="human", event_type="clip_approved",
                     reason=note.strip())
    if review and review["status"] != "approved":
        s.add(ComplianceReview(clip_id=clip.id, clip_revision_id=revision_id, status="approved",
                               findings=review["findings"], actor="human", note=note.strip()))
        s.flush()
    _require_final_approval(s, clip, revision_id)
    final_render = _enqueue_render(s, clip, "final")
    return {"candidate_status": "accepted", "compliance_status": "approved" if has_rules else "not_required",
            "render": final_render}


@router.get("/renders/{render_id}/file")
def render_file(render_id: str, s: Session = Depends(get_session, scope="function")):
    r = _get(s, Render, render_id, "render")
    if r.status != "done" or not r.path:
        raise ApiError(409, "not_ready", f"render is {r.status}")
    if r.kind == "final":
        clip = _get(s, Clip, r.clip_id, "clip")
        _require_final_approval(s, clip, r.clip_revision_id)
    return FileResponse(LocalStorage(get_settings().data_dir).abs_path(r.path), media_type="video/mp4")


@router.get("/renders/{render_id}/export")
def export_package(render_id: str, s: Session = Depends(get_session, scope="function")):
    r = _get(s, Render, render_id, "render")
    if r.status != "done" or not r.path:
        raise ApiError(409, "not_ready", f"render is {r.status}")
    clip = _get(s, Clip, r.clip_id, "clip")
    rev = _get(s, ClipRevision, r.clip_revision_id, "clip revision")
    compliance_record = _latest_compliance(s, clip.id, rev.id)
    if r.kind == "final":
        _require_final_approval(s, clip, rev.id)
    else:
        _require_compliance(s, clip, rev.id)  # a draft export is still an export
    fs = LocalStorage(get_settings().data_dir)
    video_path = fs.abs_path(r.path)
    edl = EditDecisionList.model_validate(rev.edit_decisions)
    transcript = _get(s, Transcript, edl.transcript_id, "transcript")
    doc = TranscriptDoc.model_validate(fs.read_json(transcript.words_path))
    captions = []
    plain_captions = []
    if edl.captions.enabled:
        for idx, chunk in enumerate(chunk_words([w for w in doc.words if w.e > edl.start_s and w.s < edl.end_s],
                                                edl.captions.words_per_line), 1):
            start = max(0.0, chunk[0].s - edl.start_s)
            end = min(edl.end_s - edl.start_s, chunk[-1].e - edl.start_s)
            def stamp(sec: float) -> str:
                ms = round(sec * 1000); h, ms = divmod(ms, 3_600_000); m, ms = divmod(ms, 60_000); sec_, ms = divmod(ms, 1000)
                return f"{h:02d}:{m:02d}:{sec_:02d},{ms:03d}"
            line = " ".join(w.w.strip() for w in chunk)
            plain_captions.append(line)
            captions.append(f"{idx}\n{stamp(start)} --> {stamp(end)}\n{line}\n")
    metadata = {"render_id": r.id, "kind": r.kind, "clip_id": clip.id, "revision_id": rev.id,
                "revision_no": rev.revision_no, "edit_decisions": rev.edit_decisions, "hook_text": rev.hook_text,
                "checks": r.checks, "compliance": compliance_record}
    export_dir = get_settings().data_dir / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    package_path = export_dir / f"reze-{r.id}-{compliance_record['id'] if compliance_record else 'none'}.zip"
    if not package_path.exists():
        with tempfile.NamedTemporaryFile(dir=export_dir, suffix=".tmp", delete=False) as temp:
            temp_path = Path(temp.name)
        try:
            with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_STORED) as zf:
                zf.write(video_path, "clip.mp4")
                zf.writestr("captions.srt", "\n".join(captions))
                zf.writestr("captions.txt", "\n".join(plain_captions))
                zf.writestr("hook.txt", rev.hook_text or "")
                zf.writestr("post-caption.txt", post_caption(rev.hook_text, _rules_for_clip(s, clip)))
                zf.writestr("render-report.json", json.dumps(metadata, indent=2, ensure_ascii=False))
            temp_path.replace(package_path)
        finally:
            temp_path.unlink(missing_ok=True)
    return FileResponse(package_path, media_type="application/zip", filename=f"reze-export-{r.id[:8]}.zip")

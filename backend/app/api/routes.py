"""REST API under /api/v1, bound to 127.0.0.1 (plan section 6). Week 1 resources only."""
from pathlib import Path, PurePosixPath
import re
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.errors import ApiError, not_found
from app.core.config import get_settings
from app.core.resources import free_ram_gb
from app.core.storage import LocalStorage
from app.core.tools import check_ffmpeg
from app.db import audit
from app.db.audit import snapshot
from app.db.models import (AiCall, Candidate, CandidateEvidence, DecisionEvent, EvaluationSession, HookOption, Job,
                           HumanReferenceMoment, Project, SourceVideo, Transcript)
from app.db.session import get_session
from app.jobs.runner import JobRunner
from app.operator.source_links import download_video
from app.operator.media_category import suggest_category
from app.schemas.media import CampaignHints, LanguageMode, TranscriptDoc
from engines.ai import bridge
from engines.evaluation.hit_rate import hit_rate

router = APIRouter(prefix="/api/v1")
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
MAX_SOURCE_UPLOAD_BYTES = 20 * 1024 * 1024 * 1024


def _storage() -> LocalStorage:
    return LocalStorage(get_settings().data_dir)


def _get(s: Session, model, ident: str, what: str):
    obj = s.get(model, ident)
    if obj is None:
        raise not_found(what, ident)
    return obj


# ---------------- system ----------------

@router.get("/system/status")
def system_status(s: Session = Depends(get_session, scope="function")):
    from app.core.gpu import gpu_used_mb
    import shutil
    st = get_settings()
    ff = check_ffmpeg(st.ffmpeg_path, st.ffprobe_path)
    disk = shutil.disk_usage(st.data_dir if st.data_dir.exists() else st.data_dir.parent)
    return {
        "ffmpeg": ff.__dict__, "free_ram_gb": round(free_ram_gb(), 2), "min_free_ram_gb": st.min_free_ram_gb,
        "transcribe_min_free_ram_gb": st.transcribe_min_free_ram_gb, "data_dir": str(st.data_dir),
        "render_min_free_ram_gb": st.ffmpeg_render_min_free_ram_gb,  # what the FFmpeg renders really need
        "gpu_used_mb": gpu_used_mb(), "disk_free_gb": round(disk.free / 1024**3, 1),
        "whisper_model": st.whisper_model, "whisper_compute": st.whisper_compute,
        "queue": {k: s.query(Job).filter_by(status=k).count() for k in ("queued", "running", "waiting", "failed")},
    }


# ---------------- projects and sources ----------------

class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    platform_target: Literal["tiktok", "instagram_reels", "facebook_reels"] = "tiktok"


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, s: Session = Depends(get_session, scope="function")):
    p = Project(name=body.name, platform_target=body.platform_target)
    s.add(p)
    s.flush()
    return snapshot(p)


@router.get("/projects")
def list_projects(s: Session = Depends(get_session, scope="function")):
    return [snapshot(p) for p in s.query(Project).order_by(Project.created_at.desc())]


@router.get("/projects/{pid}")
def get_project(pid: str, s: Session = Depends(get_session, scope="function")):
    p = _get(s, Project, pid, "project")
    out = snapshot(p)
    out["sources"] = [_source_out(s, x) for x in s.query(SourceVideo).filter_by(project_id=pid)
                      .order_by(SourceVideo.created_at)]
    return out


class SourceIn(BaseModel):
    path: str
    language_mode: LanguageMode = "auto"
    hotwords: str | None = Field(default=None, max_length=500)
    confirmed_category: Literal["talking_head", "podcast", "gaming", "documentary", "educational",
                                "entertainment"] | None = None
    rights_note: str | None = Field(default=None, max_length=1000)
    is_test_sample: bool = False
    analyze: bool = True


class SourceDownloadIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    language_mode: LanguageMode = "auto"
    analyze: bool = False
    confirmed_category: Literal["talking_head", "podcast", "gaming", "documentary", "educational",
                                "entertainment"] | None = None
    rights_note: str | None = Field(default=None, max_length=1000)
    is_test_sample: bool = False


def _latest_job(s: Session, target_id: str) -> dict | None:
    j = s.query(Job).filter_by(target_id=target_id).order_by(Job.created_at.desc()).first()
    return snapshot(j) if j else None


def _source_out(s: Session, src: SourceVideo) -> dict:
    out = snapshot(src)
    out["latest_job"] = _latest_job(s, src.id)
    out["candidate_count"] = s.query(Candidate).filter(Candidate.source_id == src.id,
                                                       Candidate.status != "superseded").count()
    project = s.get(Project, src.project_id)
    out["display_name"] = project.name if project else Path(src.original_path).stem
    out["category_suggestion"] = (suggest_category(Path(src.original_path).name, project.name, project.campaign_rules or {})
                                  if project and not src.confirmed_category else None)
    return out


@router.post("/projects/{pid}/sources", status_code=201)
def add_source(pid: str, body: SourceIn, s: Session = Depends(get_session, scope="function")):
    project = _get(s, Project, pid, "project")
    path = Path(body.path.strip().strip('"'))
    if not path.is_absolute() or not path.is_file():
        raise ApiError(400, "file_not_found", f"no file at {path}")
    if path.suffix.lower() not in VIDEO_EXT:
        raise ApiError(400, "unsupported_file", f"{path.suffix} is not a supported video type")
    if s.query(SourceVideo).filter_by(project_id=pid, original_path=str(path)).first():
        raise ApiError(409, "duplicate_source", "this file is already in the project")
    suggestion = suggest_category(path.name, project.name, project.campaign_rules or {})
    src = audit.create(s, SourceVideo(project_id=pid, original_path=str(path), language_mode=body.language_mode,
                                      hotwords=body.hotwords, confirmed_category=body.confirmed_category,
                                      suggested_category=body.confirmed_category or (suggestion or {}).get("category"),
                                      rights_note=body.rights_note, is_test_sample=body.is_test_sample),
                       actor="human", event_type="registered")
    s.commit()  # the job runner reads it from another session
    job_id = JobRunner.enqueue("analyze", src.id, resource="gpu") if body.analyze else None
    out = _source_out(s, src)
    out["job_id"] = job_id
    return out


@router.post("/projects/{pid}/sources/upload", status_code=201)
async def upload_source(pid: str, request: Request, filename: str = Query(min_length=1, max_length=255),
                        language_mode: LanguageMode = "auto", analyze: bool = False,
                        confirmed_category: Literal["talking_head", "podcast", "gaming", "documentary", "educational",
                                                    "entertainment"] | None = None,
                        rights_note: str | None = Query(default=None, max_length=1000), is_test_sample: bool = False,
                        s: Session = Depends(get_session, scope="function")):
    """Stream a local browser upload into Reze's managed data folder, then register it as a source."""
    project = _get(s, Project, pid, "project")
    supplied_name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    suffix = PurePosixPath(supplied_name).suffix.lower()
    stem = PurePosixPath(supplied_name).stem
    if not stem or suffix not in VIDEO_EXT:
        raise ApiError(400, "unsupported_file", "choose a supported video file (MP4, MOV, MKV, WebM, M4V, AVI)")
    clean_stem = re.sub(r'[<>:"|?*\x00-\x1f]', "_", stem)[:140].rstrip(" .") or "video"
    clean_name = f"{clean_stem}{suffix}"
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdecimal() and int(content_length) > MAX_SOURCE_UPLOAD_BYTES:
        raise ApiError(413, "upload_too_large", "video uploads are limited to 20 GiB")

    rel = f"uploads/{project.id}/{uuid4().hex}_{clean_name}"
    fs = _storage()
    destination = fs.ensure_parent(rel)
    temporary = destination.with_name(destination.name + ".uploading")
    size = 0
    try:
        with temporary.open("xb") as output:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_SOURCE_UPLOAD_BYTES:
                    raise ApiError(413, "upload_too_large", "video uploads are limited to 20 GiB")
                output.write(chunk)
        if size == 0:
            raise ApiError(400, "empty_upload", "the selected video was empty")
        temporary.replace(destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    path = destination.resolve()
    suggestion = suggest_category(clean_name, project.name, project.campaign_rules or {})
    src = audit.create(s, SourceVideo(project_id=project.id, original_path=str(path), size_bytes=size,
                                      language_mode=language_mode, confirmed_category=confirmed_category,
                                      suggested_category=confirmed_category or (suggestion or {}).get("category"),
                                      rights_note=rights_note, is_test_sample=is_test_sample),
                       actor="human", event_type="uploaded")
    s.commit()  # the job runner reads it from another session
    job_id = JobRunner.enqueue("analyze", src.id, resource="gpu") if analyze else None
    out = _source_out(s, src)
    out["job_id"] = job_id
    return out


@router.post("/projects/{pid}/sources/download", status_code=201)
def download_source(pid: str, body: SourceDownloadIn, s: Session = Depends(get_session, scope="function")):
    project = _get(s, Project, pid, "project")
    try:
        path, filename, size = download_video(body.url, _storage(), project.id)
    except ValueError as exc:
        raise ApiError(400, "source_download_failed", str(exc)) from exc
    suggestion = suggest_category(filename, project.name, project.campaign_rules or {})
    src = audit.create(s, SourceVideo(project_id=project.id, original_path=path, size_bytes=size,
                                      language_mode=body.language_mode, confirmed_category=body.confirmed_category,
                                      suggested_category=body.confirmed_category or (suggestion or {}).get("category"),
                                      rights_note=body.rights_note, is_test_sample=body.is_test_sample),
                       actor="human", event_type="downloaded_from_campaign_link",
                       reason=f"Imported {filename} from a user-supplied campaign link")
    s.commit()
    job_id = JobRunner.enqueue("analyze", src.id, resource="gpu") if body.analyze else None
    out = _source_out(s, src)
    out["job_id"] = job_id
    return out


@router.get("/sources/{sid}")
def get_source(sid: str, s: Session = Depends(get_session, scope="function")):
    return _source_out(s, _get(s, SourceVideo, sid, "source"))


class SourceMetadataIn(BaseModel):
    confirmed_category: Literal["talking_head", "podcast", "gaming", "documentary", "educational",
                                "entertainment"] | None = None
    rights_note: str | None = Field(default=None, max_length=1000)


@router.patch("/sources/{sid}/metadata")
def patch_source_metadata(sid: str, body: SourceMetadataIn, s: Session = Depends(get_session, scope="function")):
    src = _get(s, SourceVideo, sid, "source")
    changes = {key: getattr(body, key) for key in body.model_fields_set}
    if not changes:
        raise ApiError(400, "empty_update", "choose a source category or rights note to update")
    audit.update(s, src, changes, actor="human", event_type="source_metadata_updated",
                 reason="Owner confirmed source details")
    return _source_out(s, src)


@router.post("/sources/{sid}/analyze", status_code=202)
def analyze_source(sid: str, s: Session = Depends(get_session, scope="function")):
    _get(s, SourceVideo, sid, "source")
    return {"job_id": JobRunner.enqueue("analyze", sid, resource="gpu")}


class TranscriptionConfigIn(BaseModel):
    language_mode: LanguageMode
    hotwords: str | None = Field(default=None, max_length=500)


@router.put("/sources/{sid}/transcription-config")
def put_transcription_config(sid: str, body: TranscriptionConfigIn, s: Session = Depends(get_session, scope="function")):
    src = _get(s, SourceVideo, sid, "source")
    audit.update(s, src, {"language_mode": body.language_mode, "hotwords": body.hotwords}, actor="human",
                 event_type="transcription_config_changed")
    return _source_out(s, src)


@router.get("/sources/{sid}/proxy")
def source_proxy(sid: str, s: Session = Depends(get_session, scope="function")):
    src = _get(s, SourceVideo, sid, "source")
    if not src.proxy_path:
        raise ApiError(404, "no_proxy", "proxy not created yet")
    return FileResponse(_storage().abs_path(src.proxy_path), media_type="video/mp4")


@router.get("/sources/{sid}/transcript")
def source_transcript(sid: str, start: float | None = None, end: float | None = None,
                      s: Session = Depends(get_session, scope="function")):
    t = (s.query(Transcript).filter_by(source_id=sid).order_by(Transcript.created_at.desc()).first())
    if t is None:
        raise ApiError(404, "no_transcript", "no transcript yet")
    doc = TranscriptDoc.model_validate(_storage().read_json(t.words_path))
    words = [dict(i=i, **w.model_dump()) for i, w in enumerate(doc.words)
             if (start is None or w.e >= start) and (end is None or w.s <= end)]
    return {"transcript": snapshot(t), "words": words}


# ---------------- discovery and candidates ----------------

class DiscoverIn(BaseModel):
    profile: str = "default"
    campaign: CampaignHints | None = None


@router.post("/projects/{pid}/discover", status_code=202)
def discover_project(pid: str, body: DiscoverIn, s: Session = Depends(get_session, scope="function")):
    _get(s, Project, pid, "project")
    params = {"profile": body.profile, "campaign": body.campaign.model_dump() if body.campaign else None}
    jobs = [JobRunner.enqueue("discover", src.id, params) for src in s.query(SourceVideo).filter_by(project_id=pid)
            if s.query(Transcript).filter_by(source_id=src.id).first()]
    return {"job_ids": jobs}


def _blind_block(s: Session, source_ids: list[str]) -> None:
    """R5 blind protocol: AI results stay hidden until the owner's own picks are locked."""
    for ev in s.query(EvaluationSession).filter(EvaluationSession.picks_locked_at.is_(None)):
        if set(ev.source_ids) & set(source_ids):
            raise ApiError(423, "blind_protocol",
                           f"evaluation '{ev.name}' is collecting your own picks. Lock them to see candidates.",
                           detail={"evaluation_id": ev.id})


def _candidate_out(s: Session, c: Candidate) -> dict:
    out = snapshot(c)
    out["hooks"] = [snapshot(h) for h in s.query(HookOption).filter_by(candidate_id=c.id)]
    out["evidence"] = [snapshot(e) for e in s.query(CandidateEvidence).filter_by(candidate_id=c.id)]
    out["effective_start_s"] = c.adjusted_start_s if c.adjusted_start_s is not None else c.start_s
    out["effective_end_s"] = c.adjusted_end_s if c.adjusted_end_s is not None else c.end_s
    return out


@router.get("/projects/{pid}/candidates")
def list_candidates(pid: str, source_id: str | None = None, include_superseded: bool = False,
                    s: Session = Depends(get_session, scope="function")):
    q = s.query(Candidate).filter_by(project_id=pid)
    if source_id:
        q = q.filter_by(source_id=source_id)
    if not include_superseded:
        q = q.filter(Candidate.status != "superseded")
    cands = q.order_by(Candidate.source_id, Candidate.rank).all()
    _blind_block(s, sorted({c.source_id for c in cands}))
    return [_candidate_out(s, c) for c in cands]


class CandidatePatch(BaseModel):
    adjusted_start_s: float | None = Field(default=None, ge=0)
    adjusted_end_s: float | None = Field(default=None, ge=0)
    status: Literal["proposed", "accepted", "modified", "rejected"] | None = None
    chosen_hook_id: str | None = None
    reason: str | None = Field(default=None, max_length=1000)


@router.patch("/candidates/{cid}")
def patch_candidate(cid: str, body: CandidatePatch, s: Session = Depends(get_session, scope="function")):
    c = _get(s, Candidate, cid, "candidate")
    _blind_block(s, [c.source_id])
    src = s.get(SourceVideo, c.source_id)
    changes = body.model_dump(exclude_unset=True, exclude={"reason"})
    start = changes.get("adjusted_start_s", c.adjusted_start_s if c.adjusted_start_s is not None else c.start_s)
    end = changes.get("adjusted_end_s", c.adjusted_end_s if c.adjusted_end_s is not None else c.end_s)
    if start is not None and end is not None and end - start < 1.0:
        raise ApiError(400, "invalid_times", "end must be at least 1 s after start")
    if src.duration_s and end and end > src.duration_s + 0.01:
        raise ApiError(400, "invalid_times", f"end is past the source duration ({src.duration_s:.2f} s)")
    if ("adjusted_start_s" in changes or "adjusted_end_s" in changes) and "status" not in changes \
            and c.status == "proposed":
        changes["status"] = "modified"
    if "chosen_hook_id" in changes and changes["chosen_hook_id"] is not None:
        hooks = s.query(HookOption).filter_by(candidate_id=cid).all()
        if changes["chosen_hook_id"] not in {h.id for h in hooks}:
            raise ApiError(400, "invalid_hook", "hook does not belong to this candidate")
        for h in hooks:
            want = h.id == changes["chosen_hook_id"]
            audit.update(s, h, {"chosen": want, "chosen_by": "human" if want else None}, actor="human")
    audit.update(s, c, changes, actor="human", reason=body.reason)
    return _candidate_out(s, c)


class HookIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)


@router.post("/candidates/{cid}/hooks", status_code=201)
def add_hook(cid: str, body: HookIn, s: Session = Depends(get_session, scope="function")):
    c = _get(s, Candidate, cid, "candidate")
    h = audit.create(s, HookOption(candidate_id=c.id, text=body.text.strip(), hook_type="quote", source="human"),
                     actor="human")
    return snapshot(h)


@router.get("/candidates/{cid}/audit")
def candidate_audit(cid: str, s: Session = Depends(get_session, scope="function")):
    _get(s, Candidate, cid, "candidate")
    hook_ids = [h.id for h in s.query(HookOption).filter_by(candidate_id=cid)]
    evs = (s.query(DecisionEvent).filter(DecisionEvent.entity_id.in_([cid, *hook_ids]))
           .order_by(DecisionEvent.created_at, DecisionEvent.id))
    return [snapshot(e) for e in evs]


# ---------------- jobs ----------------

def _runner():
    from app.main import runner
    return runner


@router.get("/jobs")
def list_jobs(status: str | None = None, limit: int = Query(50, le=500), s: Session = Depends(get_session, scope="function")):
    q = s.query(Job)
    if status:
        q = q.filter_by(status=status)
    jobs = q.order_by(Job.created_at.desc()).limit(limit).all()
    from app.api.workspace import job_source_names
    names = job_source_names(s, jobs)
    return [{**snapshot(j), "source_name": names.get(j.target_id)} for j in jobs]


@router.get("/jobs/{jid}")
def get_job(jid: str, s: Session = Depends(get_session, scope="function")):
    return snapshot(_get(s, Job, jid, "job"))


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: str):
    if not _runner().cancel(jid):
        raise ApiError(409, "not_cancellable", "job is not queued or running")
    return {"ok": True}


@router.post("/jobs/{jid}/prioritize")
def prioritize_job(jid: str, s: Session = Depends(get_session, scope="function")):
    j = _get(s, Job, jid, "job")
    if j.status not in ("queued", "running", "waiting"):
        raise ApiError(409, "not_active", "only active jobs can be moved to the front")
    s.commit()
    return {"priority": JobRunner.prioritize(jid)}


@router.post("/jobs/{jid}/resume")
def resume_job(jid: str):
    if not JobRunner.resume(jid):
        raise ApiError(409, "not_resumable", "only failed or cancelled jobs can be resumed")
    return {"ok": True}


# ---------------- paste-in bridge ----------------

class BridgePromptIn(BaseModel):
    source_id: str
    top_n: int = Field(default=10, ge=1, le=30)


@router.post("/ai/bridge/prompt", status_code=201)
def bridge_prompt(body: BridgePromptIn, s: Session = Depends(get_session, scope="function")):
    src = _get(s, SourceVideo, body.source_id, "source")
    _blind_block(s, [src.id])
    cands = (s.query(Candidate).filter(Candidate.source_id == src.id, Candidate.status != "superseded")
             .order_by(Candidate.rank).limit(body.top_n).all())
    if not cands:
        raise ApiError(409, "no_candidates", "run discovery first")
    fs = _storage()
    items = []
    for c in cands:
        t = s.get(Transcript, c.transcript_id)
        doc = TranscriptDoc.model_validate(fs.read_json(t.words_path))
        text = "".join(w.w for w in doc.words if w.s >= c.start_s - 0.01 and w.e <= c.end_s + 0.01)
        items.append({"id": c.id, "start_s": c.start_s, "end_s": c.end_s, "target": c.target, "text": text})
    prompt = bridge.build_prompt(items)
    call = AiCall(provider="paste_in_bridge", purpose="rank_candidates", project_id=src.project_id,
                  source_id=src.id, prompt_hash=audit.config_hash({"p": prompt}), prompt_path="pending",
                  candidate_ids=[c.id for c in cands])
    s.add(call)
    s.flush()
    call.prompt_path = f"ai_calls/{call.id}/prompt.txt"
    p = fs.ensure_parent(call.prompt_path)
    p.write_text(prompt, encoding="utf-8")
    return {"call_id": call.id, "prompt": prompt, "candidate_count": len(cands)}


class BridgeResponseIn(BaseModel):
    call_id: str
    text: str = Field(min_length=1, max_length=200_000)


@router.post("/ai/bridge/response")
def bridge_response(body: BridgeResponseIn, s: Session = Depends(get_session, scope="function")):
    call = _get(s, AiCall, body.call_id, "AI call")
    if call.status != "awaiting_response":
        raise ApiError(409, "call_closed", f"this call is {call.status}")
    fs = _storage()
    call.attempts += 1
    rel = f"ai_calls/{call.id}/response_{call.attempts}.txt"
    fs.ensure_parent(rel).write_text(body.text, encoding="utf-8")
    call.response_path = rel
    try:
        resp = bridge.parse_response(body.text, set(call.candidate_ids))
    except bridge.BridgeError as exc:
        call.valid_json, call.last_error = False, str(exc)
        left = bridge.MAX_ATTEMPTS - call.attempts
        if left <= 0:
            call.status = "needs_human"
        s.commit()
        raise ApiError(422, "invalid_ai_reply", str(exc),
                       detail={"attempts_left": max(0, left), "status": call.status})
    call.valid_json, call.status = True, "applied"
    for item in resp.rankings:
        c = s.get(Candidate, item.candidate_id)
        audit.update(s, c, {"score_total": item.score, "selection_rationale": item.rationale, "scored_by": "ai",
                            "weaknesses": list(dict.fromkeys([*c.weaknesses, *item.weaknesses]))},
                     actor="ai", actor_detail=f"paste-in bridge call {call.id}", event_type="ai_ranked")
        for h in item.hooks:
            audit.create(s, HookOption(candidate_id=c.id, text=h, hook_type="ai", source="ai"), actor="ai",
                         actor_detail=f"paste-in bridge call {call.id}")
    # Re-rank this source: AI-scored first by score, then the rest by their heuristic score.
    cands = (s.query(Candidate).filter(Candidate.source_id == call.source_id, Candidate.status != "superseded")
             .all())
    cands.sort(key=lambda c: (c.scored_by != "ai", -c.score_total))
    for rank, c in enumerate(cands, start=1):
        audit.update(s, c, {"rank": rank}, actor="system", event_type="reranked")
    return {"applied": len(resp.rankings), "call_id": call.id}


# ---------------- evaluation (blind protocol and hit rate) ----------------

class EvaluationIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    source_ids: list[str] = Field(min_length=1)


@router.post("/evaluations", status_code=201)
def create_evaluation(body: EvaluationIn, s: Session = Depends(get_session, scope="function")):
    for sid in body.source_ids:
        _get(s, SourceVideo, sid, "source")
    ev = EvaluationSession(name=body.name, source_ids=body.source_ids)
    s.add(ev)
    s.flush()
    return snapshot(ev)


@router.get("/evaluations")
def list_evaluations(s: Session = Depends(get_session, scope="function")):
    return [snapshot(e) for e in s.query(EvaluationSession).order_by(EvaluationSession.created_at.desc())]


@router.get("/evaluations/{eid}")
def get_evaluation(eid: str, s: Session = Depends(get_session, scope="function")):
    ev = _get(s, EvaluationSession, eid, "evaluation")
    out = snapshot(ev)
    out["moments"] = [snapshot(m) for m in s.query(HumanReferenceMoment).filter_by(session_id=eid)
                      .order_by(HumanReferenceMoment.source_id, HumanReferenceMoment.start_s)]
    return out


class MomentIn(BaseModel):
    source_id: str
    start_s: float = Field(ge=0)
    end_s: float = Field(gt=0)
    label: str | None = Field(default=None, max_length=500)


@router.post("/evaluations/{eid}/moments", status_code=201)
def add_moment(eid: str, body: MomentIn, s: Session = Depends(get_session, scope="function")):
    ev = _get(s, EvaluationSession, eid, "evaluation")
    if body.source_id not in ev.source_ids:
        raise ApiError(400, "source_not_in_evaluation", "source is not part of this evaluation")
    if body.end_s - body.start_s < 1:
        raise ApiError(400, "invalid_times", "a moment must be at least 1 s long")
    m = audit.create(s, HumanReferenceMoment(session_id=eid, source_id=body.source_id, start_s=body.start_s,
                                             end_s=body.end_s, label=body.label,
                                             entered_before_ai_results=ev.picks_locked_at is None), actor="human")
    return snapshot(m)


@router.post("/evaluations/{eid}/lock")
def lock_evaluation(eid: str, s: Session = Depends(get_session, scope="function")):
    from app.core.ids import utcnow
    ev = _get(s, EvaluationSession, eid, "evaluation")
    if ev.picks_locked_at is None:
        if not s.query(HumanReferenceMoment).filter_by(session_id=eid).count():
            raise ApiError(400, "no_picks", "add at least one of your own picks before locking")
        ev.picks_locked_at = utcnow()
    return snapshot(ev)


@router.get("/evaluations/{eid}/report")
def evaluation_report(eid: str, s: Session = Depends(get_session, scope="function")):
    ev = _get(s, EvaluationSession, eid, "evaluation")
    if ev.picks_locked_at is None:
        raise ApiError(423, "blind_protocol", "lock your picks first")
    refs = [m for m in s.query(HumanReferenceMoment).filter_by(session_id=eid) if m.entered_before_ai_results]
    cands = (s.query(Candidate).filter(Candidate.source_id.in_(ev.source_ids), Candidate.status != "superseded")
             .order_by(Candidate.rank).all())
    return hit_rate(refs, cands, ev.source_ids)

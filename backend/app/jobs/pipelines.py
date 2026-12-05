"""Job pipelines. Each step is idempotent: it checks its cache key before doing work, so resume and re-runs are cheap.

analyze(source):  probe -> audio -> proxy -> transcribe (heavy) -> discover
discover(source): discover only (e.g. after editing the profile)
"""
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

from app.core.config import REPO_ROOT, get_settings
from app.core.storage import LocalStorage
from app.core.tools import check_ffmpeg
from app.db import audit
from app.db.models import (Candidate, CandidateEvidence, Clip, ClipRevision, ComplianceReview, EvaluationSession,
                           HookOption, Job, Project, Render, Run, SourceVideo, Transcript, TranscriptSegment)
from app.db.session import session_scope
from app.core.resources import free_ram_gb
from app.jobs.runner import PIPELINES, NeedRam, Step, StepContext
from app.operator.preferences import load_preferences
from app.schemas.clips import EditDecisionList
from app.schemas.media import CampaignHints, SourceSpec, TranscriptDoc, TranscriptionConfig
from engines.analysis import transcribe as tx
from engines.ingest import commands, probe
from engines.ingest.run import run_ffmpeg
from engines.intelligence.hook_writer import hype_hooks
from engines.intelligence.moments import FINDER_VERSION, SWEARS, _overlap, discover
from engines.intelligence.niche import NICHES, detect_niche, niche_profile, niche_style
from engines.intelligence.profile import load_profile
from engines.intelligence.visual_moments import analyze_visual_trailer

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def storage() -> LocalStorage:
    return LocalStorage(get_settings().data_dir)


def app_commit() -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                           text=True, timeout=5, creationflags=NO_WINDOW)
        return r.stdout.strip() or None if r.returncode == 0 else None
    except OSError:
        return None


def _source(s, sid: str) -> SourceVideo:
    src = s.get(SourceVideo, sid)
    if src is None:
        raise LookupError(f"source {sid} not found")
    return src


# ---------- steps ----------

def step_probe(ctx: StepContext) -> None:
    st = get_settings()
    with session_scope() as s:
        src = _source(s, ctx.target_id)
        path = Path(src.original_path)
        if not path.is_file():
            raise FileNotFoundError(f"source file missing: {path}")
        size = path.stat().st_size
        if (src.sha256 and src.size_bytes == size and src.duration_s
                and (src.probe or {}).get("schema_version") == SourceSpec.model_fields["schema_version"].default):
            return  # cached
    digest = probe.sha256_file(path)
    ctx.check_cancel()
    raw = probe.ffprobe(st.ffprobe_path, path)
    spec = probe.spec_from_probe(raw, digest, size)
    with session_scope() as s:
        src = _source(s, ctx.target_id)
        twin = s.query(SourceVideo).filter(SourceVideo.project_id == src.project_id, SourceVideo.sha256 == digest,
                                           SourceVideo.id != src.id).first()
        if twin:  # (project, sha256) is unique: say which video it duplicates instead of a database error
            raise RuntimeError(f"this video is already in the project as '{Path(twin.original_path).name}'; "
                               "open that one instead")
        audit.update(s, src, {"sha256": spec.sha256, "size_bytes": spec.size_bytes, "duration_s": spec.duration_s,
                              "width": spec.width, "height": spec.height, "fps": spec.fps,
                              "has_audio": spec.has_audio, "probe": spec.model_dump(), "status": "probed"},
                     actor="system", event_type="probed")


def step_audio(ctx: StepContext) -> None:
    st, fs = get_settings(), storage()
    with session_scope() as s:
        src = _source(s, ctx.target_id)
        if not src.has_audio:
            raise RuntimeError("source has no audio track: nothing to transcribe")
        rel = f"sources/{src.id}/audio16k.wav"
        if src.audio_path == rel and fs.exists(rel):
            return
        original = Path(src.original_path)
    run_ffmpeg(commands.extract_audio(st.ffmpeg_path, original, fs.abs_path(rel)), ctx, fs.abs_path(rel))
    with session_scope() as s:
        audit.update(s, _source(s, ctx.target_id), {"audio_path": rel}, actor="system", event_type="audio_extracted")


def step_proxy(ctx: StepContext) -> None:
    st, fs = get_settings(), storage()
    with session_scope() as s:
        src = _source(s, ctx.target_id)
        rel = f"sources/{src.id}/proxy.mp4"
        if src.proxy_path == rel and fs.exists(rel):
            return
        original = Path(src.original_path)
    nvenc = check_ffmpeg(st.ffmpeg_path, st.ffprobe_path).nvenc
    try:
        run_ffmpeg(commands.proxy(st.ffmpeg_path, original, fs.abs_path(rel), st.proxy_height, nvenc), ctx,
                   fs.abs_path(rel))
    except RuntimeError:
        if not nvenc:
            raise
        run_ffmpeg(commands.proxy(st.ffmpeg_path, original, fs.abs_path(rel), st.proxy_height, False), ctx,
                   fs.abs_path(rel))  # NVENC can fail on odd sizes; x264 always works
    with session_scope() as s:
        audit.update(s, _source(s, ctx.target_id), {"proxy_path": rel}, actor="system", event_type="proxy_created")


def transcription_config(src: SourceVideo, params: dict) -> TranscriptionConfig:
    st = get_settings()
    return TranscriptionConfig(
        model=params.get("whisper_model", st.whisper_model), compute_type=st.whisper_compute,
        device=params.get("whisper_device", st.whisper_device), beam_size=st.whisper_beam_size,
        language_mode=src.language_mode, hotwords=src.hotwords, low_prob_threshold=st.low_prob_threshold)


def step_transcribe(ctx: StepContext) -> None:
    fs = storage()
    with session_scope() as s:
        src = _source(s, ctx.target_id)
        cfg = transcription_config(src, ctx.params)
        cfg_hash = audit.snapshot_config(s, "transcription", cfg.model_dump())
        input_hash = audit.config_hash({"source": src.sha256, "config": cfg_hash})
        if s.query(Transcript).filter_by(source_id=src.id, input_hash=input_hash).first():
            return  # cached: same audio, same settings
        wav = fs.abs_path(src.audio_path)
    st = get_settings()
    chunk_rel = f"transcripts/partial/{input_hash}"

    def between_chunks():
        # The model is loaded here (~1.6 GB), so the bar is lower than the 3 GB start limit. Raising NeedRam
        # unloads the model; the job waits for the start limit again and resumes at the next unsaved chunk.
        ctx.check_cancel()
        free = free_ram_gb()
        if free < st.transcribe_pause_below_free_gb:
            raise NeedRam(f"paused between chunks: only {free:.1f} GB RAM free. "
                          f"Continues when {st.transcribe_min_free_ram_gb:.1f} GB is free.")

    doc = tx.transcribe(wav, cfg, fs.abs_path(chunk_rel), st.transcribe_chunk_minutes * 60,
                        check_cancel=ctx.check_cancel, between_chunks=between_chunks, progress=ctx.progress)
    # Chunk boundaries shape the transcript, so they belong in the run record (reproducibility, plan R2.4).
    chunk_plan = fs.read_json(f"{chunk_rel}/plan.json")
    with session_scope() as s:
        src = _source(s, ctx.target_id)
        st = get_settings()
        info = check_ffmpeg(st.ffmpeg_path, st.ffprobe_path)
        run = Run(kind="transcribe", app_commit=app_commit(), ffmpeg_version=info.version, whisper_model=cfg.model,
                  params={"source_id": src.id, "config_snapshot": cfg_hash, "chunk_plan": chunk_plan})
        s.add(run)
        s.flush()
        t = Transcript(source_id=src.id, run_id=run.id, model=cfg.model, compute_type=cfg.compute_type,
                       language_mode=cfg.language_mode, detected_language=doc.detected_language,
                       detected_language_prob=doc.detected_language_prob,
                       initial_prompt_hash=tx.prompt_hash(cfg.language_mode), hotwords=cfg.hotwords,
                       words_path="pending", segment_count=len(doc.segments), word_count=len(doc.words),
                       avg_word_prob=round(sum(w.p for w in doc.words) / len(doc.words), 4) if doc.words else None,
                       low_prob_count=sum(1 for w in doc.words if w.low), config_snapshot_id=cfg_hash,
                       input_hash=input_hash,
                       # Taglish defaults to review-every-line until scored (decision 0001)
                       review_status="review_every_line" if doc.detected_language == "tl" else "unreviewed")
        audit.fill_defaults(t)
        t.words_path = fs.write_json(f"transcripts/{t.id}.json", doc.model_dump())
        audit.create(s, t, actor="system", run_id=run.id, actor_detail=f"faster-whisper {cfg.model}")
        for seg in doc.segments:
            s.add(TranscriptSegment(transcript_id=t.id, idx=seg.idx, start_s=seg.start_s, end_s=seg.end_s,
                                    text=seg.text, word_start_idx=seg.word_start_idx,
                                    word_end_idx=seg.word_end_idx, avg_prob=seg.avg_prob))
        audit.update(s, src, {"status": "transcribed"}, actor="system", event_type="transcribed", run_id=run.id)
    shutil.rmtree(fs.abs_path(chunk_rel), ignore_errors=True)  # checkpoints are merged into the transcript now


def step_discover(ctx: StepContext) -> None:
    fs = storage()
    profile_name = ctx.params.get("profile", "default")
    prof = load_profile(profile_name)
    campaign = CampaignHints.model_validate(ctx.params.get("campaign") or {})
    with session_scope() as s:
        src = _source(s, ctx.target_id)
        t = (s.query(Transcript).filter_by(source_id=src.id).order_by(Transcript.created_at.desc()).first())
        if t is None:
            raise RuntimeError("no transcript yet: run analyze first")
        category = src.confirmed_category
        doc = TranscriptDoc.model_validate(fs.read_json(t.words_path))
        niche, niche_info = _pick_niche(ctx.params.get("niche"), doc, src)
        prof = niche_profile(prof, niche)
        if niche != src.suggested_category:
            audit.update(s, src, {"suggested_category": niche}, actor="heuristic", event_type="niche_detected",
                         reason=f"{niche_info['label']} (confidence {niche_info['confidence']}; "
                                f"evidence: {', '.join(niche_info['evidence']) or 'none'})")
        memory_profile = None
        if category:
            from app.operator.memory import load_style_profile
            memory_profile = load_style_profile(category)
        from engines.intelligence.visual_moments import VISUAL_FINDER_VERSION
        prof_hash = audit.snapshot_config(s, "profile", {**prof, "_finder_version": FINDER_VERSION,
                                                          "_visual_finder_version": VISUAL_FINDER_VERSION,
                                                          "_memory_profile": memory_profile.model_dump() if memory_profile else None,
                                                          "_category": category})
        camp_hash = audit.snapshot_config(s, "campaign_rules", campaign.model_dump())
        snapshots = sorted([prof_hash, camp_hash])
        live = s.query(Candidate).filter(Candidate.transcript_id == t.id, Candidate.status != "superseded").all()
        if live and all(sorted(c.config_snapshot_ids) == snapshots for c in live):
            return  # cached: same transcript, same profile and campaign
        if category == "gaming" and not doc.words:
            ctx.require_ram("ffmpeg_render_min_free_ram_gb")
            media_path = Path(src.proxy_path) if src.proxy_path and Path(src.proxy_path).is_file() else Path(src.original_path)
            windows = analyze_visual_trailer(media_path, src.duration_s or 0,
                min_s=memory_profile.min_clip_s if memory_profile else 10.0,
                max_s=memory_profile.max_clip_s if memory_profile else 15.0,
                progress_cb=ctx.progress)
            from app.schemas.moments import CandidateMoment, DiscoveryResult
            result = DiscoveryResult(candidates=[CandidateMoment(
                start_s=w.start_s, end_s=w.end_s, target="segment", topic="Gaming trailer",
                structure="visual_highlight", selection_rationale=(
                    "Visual-only activity ranking: sampled for motion and scene changes. This is not semantic or audience prediction; review the footage manually."),
                feature_scores={"frame_activity": min(100.0, w.frame_activity * 4),
                                "scene_change_rate": min(100.0, w.scene_change_rate * 500),
                                "visual_activity": w.score}, score_total=w.score,
                strengths=["No speech required", "Trailer activity and shot changes sampled locally"],
                weaknesses=["Visual-only heuristic; verify that the moment is coherent, campaign-safe, and well-framed."],
                confidence=min(0.42, w.score / 250), evidence=[], hooks=[])
                for w in windows], notes=["Visual-only gaming trailer discovery; no speech transcript was available."])
        else:
            result = discover(doc, prof, campaign, media_duration_s=src.duration_s)
        run = Run(kind="discover", app_commit=app_commit(), ai_provider="heuristic",
                  params={"source_id": src.id, "transcript_id": t.id, "profile": profile_name,
                          "snapshots": snapshots, "notes": result.notes})
        s.add(run)
        s.flush()
        for c in live:  # replace untouched machine proposals; keep anything a human acted on
            if c.status == "proposed":
                audit.update(s, c, {"status": "superseded"}, actor="system", run_id=run.id,
                             reason="re-discovered with a new profile, campaign or transcript")
        for rank, cm in enumerate(result.candidates, start=1):
            c = audit.create(s, Candidate(
                project_id=src.project_id, source_id=src.id, transcript_id=t.id, run_id=run.id,
                start_s=cm.start_s, end_s=cm.end_s, target=cm.target, topic=cm.topic, structure=cm.structure,
                selection_rationale=cm.selection_rationale, feature_scores=cm.feature_scores,
                score_total=cm.score_total, strengths=cm.strengths, weaknesses=cm.weaknesses,
                confidence=cm.confidence, rank=rank, scored_by="heuristic", config_snapshot_ids=snapshots),
                actor="heuristic", run_id=run.id, actor_detail=f"profile {profile_name}")
            for ev in cm.evidence:
                audit.create(s, CandidateEvidence(candidate_id=c.id, transcript_id=t.id, **ev.model_dump()),
                             actor="heuristic", run_id=run.id)
            for h in cm.hooks:
                audit.create(s, HookOption(candidate_id=c.id, text=h.text, hook_type=h.hook_type,
                                           source="heuristic", score=h.score), actor="heuristic", run_id=run.id)
        audit.update(s, src, {"status": "candidates_ready"}, actor="system", event_type="discovered", run_id=run.id)


PIPELINES["analyze"] = lambda params: [
    Step("probe", step_probe), Step("audio", step_audio), Step("proxy", step_proxy),
    Step("transcribe", step_transcribe, heavy=True, ram_setting="transcribe_min_free_ram_gb"),
    Step("discover", step_discover)]
PIPELINES["discover"] = lambda params: [Step("discover", step_discover)]


_TOPIC_WORDS = {w for n in NICHES.values() for k in n["keywords"] for w in k.split()}


def _hook_shape(text: str) -> str:
    """The hook's template without topic words or numbers: "Most people get money wrong" and "Most people get trading
    wrong" share a shape, so one batch doesn't repeat a format."""
    return " ".join(w for w in re.findall(r"[a-z']+", text.casefold()) if w not in _TOPIC_WORDS)


def _good_hook(text: str) -> bool:
    """Worth putting on screen: 3+ words, a complete line (not cut off with "…") and no profanity."""
    return len(text.split()) >= 3 and not text.rstrip().endswith("…") and not SWEARS.search(text)


def pick_hook(texts: list[tuple[str, str | None]], *, niche: str | None, rules: dict, subject: str | None,
              speech: str, used: set[str], key: str) -> tuple[str, str | None] | None:
    """(text, source) for the on-screen hook, following the campaign rules: a short required phrase the clip never says
    goes into the hook, and no hook uses a prohibited phrase. Gaming (and any clip that needs a required phrase) gets
    hype reaction lines, rotated per clip; otherwise the clip's own hooks. One hook shape per batch (`used`)."""
    from app.api.clips import _words_only
    banned = [_words_only(x) for x in rules.get("prohibited_phrases", [])]
    allowed = lambda text: _good_hook(text) and not any(b in _words_only(text) for b in banned)  # noqa: E731
    said = _words_only(speech)
    missing = next((x for x in rules.get("required_phrases", []) if len(x) <= 40 and not x.startswith(("#", "@"))
                    and _words_only(x) not in said), None)
    # On-screen lines the brief gives word for word (a quoted line in the video checks) beat anything Reze writes.
    brief = [m.group(1).strip() for x in rules.get("manual_checks", [])
             if (m := re.fullmatch(r'\s*["“](.{8,120})["”]\s*', x)) and not re.search(r"[#@]", m.group(1))
             and 3 <= len(m.group(1).split()) <= 16 and (not missing or _words_only(missing) in _words_only(m.group(1)))]
    hype = brief or (hype_hooks(missing or subject) if missing or niche == "gaming" else [])
    if hype:
        k = int(hashlib.sha1(key.encode()).hexdigest(), 16) % len(hype)
        hype = hype[k:] + hype[:k]
    source = "brief" if brief else "hype"
    pool = [(x, source) for x in hype if allowed(x)] + ([] if missing else [h for h in texts if allowed(h[0])])
    return next((h for h in pool if _hook_shape(h[0]) not in used), pool[0] if pool else None)


def _pick_niche(requested: str | None, doc: TranscriptDoc, src: SourceVideo) -> tuple[str, dict]:
    """The owner's choice wins; otherwise detect from the transcript and the file name (titles for pasted links)."""
    if requested in NICHES:
        return requested, {"label": NICHES[requested]["label"], "confidence": 1.0, "evidence": ["chosen by owner"]}
    text = " ".join(w.w for w in doc.words)
    wpm = len(doc.words) / (src.duration_s / 60) if src.duration_s else None
    from app.operator.source_links import display_name
    info = detect_niche(text, display_name(src.original_path).replace("_", " "), wpm)
    return info["niche"], info


MAX_AUTO_CLIPS = 10


def step_prepare_drafts(ctx: StepContext) -> None:
    """Create immutable revisions from the top local candidates, styled for the video's niche, and queue renders.
    kind=final with auto_approve (Autopilot) makes ready-to-post clips when the project has no campaign rules; with
    campaign rules the clips stay drafts until the owner records the compliance decision (CLAUDE.md)."""
    top_n = max(1, min(MAX_AUTO_CLIPS, int(ctx.params.get("top_n", 3))))
    with session_scope() as s:
        job = s.get(Job, ctx.job_id)
        if job.result and job.result.get("workflow") == "prepare_drafts":
            return  # idempotent if the runner retries after a committed preparation step
        src = _source(s, ctx.target_id)
        project = s.get(Project, src.project_id)
        if any(src.id in (evaluation.source_ids or []) for evaluation in
               s.query(EvaluationSession).filter(EvaluationSession.picks_locked_at.is_(None)).all()):
            raise RuntimeError("blind evaluation is collecting this source; lock its picks before preparing AI clips")
        candidates = (s.query(Candidate).filter_by(source_id=src.id)
                      .filter(Candidate.status.notin_(("rejected", "superseded")))
                      .order_by(Candidate.score_total.desc(), Candidate.confidence.desc(), Candidate.created_at.desc(),
                                Candidate.rank.asc())
                      .all())
        # One clip per moment: a re-run keeps the owner's accepted picks and finds the same windows again, and the
        # punchline and segment finders can land on the same stretch.
        picked: list[Candidate] = []
        for c in candidates:
            if len(picked) < top_n and all(_overlap((c.start_s, c.end_s), (p.start_s, p.end_s)) <= 0.5 for p in picked):
                picked.append(c)
        candidates = picked
        if not candidates:
            job.result = {"workflow": "prepare_drafts", "source_id": src.id, "clips": [],
                          "message": "No eligible clip candidates were found."}
            return

        from app.api.clips import _compliance_findings, _rules_hash, render_hash

        prefs = load_preferences()
        transcript = (s.query(Transcript).filter_by(source_id=src.id)
                      .order_by(Transcript.created_at.desc()).first())
        doc = TranscriptDoc.model_validate(storage().read_json(transcript.words_path)) if transcript else None
        category_profile = None
        if src.confirmed_category:
            from app.operator.memory import load_style_profile
            category_profile = load_style_profile(src.confirmed_category)
        rules = project.campaign_rules or {}
        has_rules = any(rules.get(k) for k in ("required_phrases", "prohibited_phrases", "manual_checks"))
        kind = "final" if ctx.params.get("kind") == "final" and not has_rules else "draft"
        auto_approve = bool(ctx.params.get("auto_approve")) and kind == "final"
        niche = ctx.params.get("niche") if ctx.params.get("niche") in NICHES else src.suggested_category
        style = niche_style(niche)
        prepared = []
        used_shapes: set[str] = set()
        for candidate in candidates:
            clip = s.query(Clip).filter_by(candidate_id=candidate.id).one_or_none()
            if clip is None:
                clip = audit.create(s, Clip(project_id=src.project_id, candidate_id=candidate.id, source_id=src.id),
                                    actor="heuristic", reason="autonomous draft preparation")
                hooks = (s.query(HookOption).filter_by(candidate_id=candidate.id)
                         .order_by(HookOption.score.is_(None), HookOption.score.desc(), HookOption.id).all())
                start = candidate.adjusted_start_s if candidate.adjusted_start_s is not None else candidate.start_s
                end = candidate.adjusted_end_s if candidate.adjusted_end_s is not None else candidate.end_s
                visual_only = not doc or not doc.words
                # The owner's pick, else a hook that follows the campaign rules (starts a real sentence: a pause can
                # split "Let me ask you" into "me ask you"); no hook beats a broken one.
                owner = next((h for h in hooks if h.id == candidate.chosen_hook_id), None)
                chosen_hook = (owner.text, owner.source) if owner else pick_hook(
                    [(h.text, h.source) for h in hooks if h.text[:1].isupper() or h.text[:1].isdigit()],
                    niche=niche, rules=rules, subject=project.name if has_rules else None,
                    speech=" ".join(w.w for w in doc.words if w.e > start and w.s < end) if doc else "",
                    used=used_shapes, key=candidate.id)
                if chosen_hook:
                    used_shapes.add(_hook_shape(chosen_hook[0]))
                # Priority: the owner's saved style for this category, then the niche preset, then preferences.
                crop_mode = category_profile.crop_mode if category_profile else (
                    "center" if src.confirmed_category == "gaming" else (style or {}).get("crop", prefs.crop_mode))
                if ctx.params.get("framing") == "fit":  # owner's choice: keep the whole original frame
                    crop_mode = "fit"
                captions_enabled = not visual_only or bool(category_profile and category_profile.visual_only_captions)
                # A hype line needs no speech, so silent trailers still get one.
                hook_enabled = (category_profile.hook_enabled if category_profile else (style or {}).get("hook", True)) \
                    and (not visual_only or bool(chosen_hook and chosen_hook[1] in ("hype", "brief")))
                if category_profile:
                    cap = {"style": category_profile.caption_style, "words_per_line": category_profile.words_per_line,
                           "y": category_profile.caption_y}
                elif style:
                    cap = {"style": style["caption_style"], "words_per_line": style["words_per_line"],
                           "y": style["caption_y"], "uppercase": style["uppercase"], "highlight": style["highlight"],
                           **({"size": style["size"]} if "size" in style else {})}
                else:
                    cap = {"style": prefs.caption_style, "words_per_line": prefs.words_per_line, "y": prefs.caption_y}
                edl = EditDecisionList(source_id=src.id, transcript_id=candidate.transcript_id,
                                       start_s=start, end_s=end,
                                       crop={"mode": crop_mode, "background": ctx.params.get("background", "blur")},
                                       captions={"enabled": captions_enabled, **cap,
                                                 "avoid_burned_text": prefs.avoid_burned_text},
                                       hook={"enabled": hook_enabled,  # a kept frame gets its title above it
                                             "style": "title" if crop_mode == "fit" else (style or {}).get("hook_style", "box")},
                                       loudness_lufs=prefs.loudness_lufs)
                revision = audit.create(s, ClipRevision(
                    clip_id=clip.id, revision_no=1, parent_revision_id=None, edit_decisions=edl.model_dump(),
                    hook_text=chosen_hook[0] if chosen_hook else None,
                    hook_source=chosen_hook[1] if chosen_hook else None,
                    created_by="heuristic", note="Prepared automatically for owner review"),
                    actor="heuristic", reason="top-ranked candidate draft")
                audit.update(s, clip, {"current_revision_id": revision.id}, actor="heuristic",
                             event_type="revision_set", reason="autonomous draft preparation")
            else:
                revision = s.get(ClipRevision, clip.current_revision_id)
                if revision is None:
                    continue

            if any(rules.get(k) for k in ("required_phrases", "prohibited_phrases", "manual_checks")):
                current_hash = _rules_hash(rules)
                review = (s.query(ComplianceReview).filter_by(clip_id=clip.id, clip_revision_id=revision.id)
                          .order_by(ComplianceReview.created_at.desc(), ComplianceReview.id.desc()).first())
                has_current_rules = review and any(
                    f.get("kind") == "rules_snapshot" and f.get("hash") == current_hash for f in review.findings)
                if not has_current_rules:
                    findings = _compliance_findings(s, clip, revision, rules)
                    findings.append({"kind": "rules_snapshot", "hash": current_hash, "rules": rules})
                    s.add(ComplianceReview(clip_id=clip.id, clip_revision_id=revision.id, status="pending",
                                           findings=findings, actor="system",
                                           note="Automated exact-phrase checks; owner review required"))

            if auto_approve and candidate.status != "accepted":
                audit.update(s, candidate, {"status": "accepted"}, actor="system", event_type="auto_approved",
                             reason="Owner started Autopilot with auto-approve on; no campaign rules on this project")
            settings_hash = render_hash(revision.id, kind, rules)
            render = (s.query(Render).filter_by(settings_hash=settings_hash, status="done")
                      .order_by(Render.created_at.desc()).first())
            if render is None:
                render = (s.query(Render).filter_by(settings_hash=settings_hash, status="queued",
                                                    job_id=ctx.job_id).order_by(Render.created_at.desc()).first())
            if render is None:
                render = Render(clip_id=clip.id, clip_revision_id=revision.id, kind=kind,
                                settings_hash=settings_hash, job_id=ctx.job_id)
                s.add(render)
                s.flush()
            prepared.append({"clip_id": clip.id, "candidate_id": candidate.id, "revision_id": revision.id,
                             "render_id": render.id, "rank": candidate.rank, "score": candidate.score_total,
                             "topic": candidate.topic, "status": candidate.status, "kind": kind})

        job.result = {"workflow": "prepare_drafts", "source_id": src.id, "clips": prepared, "kind": kind,
                      "niche": src.suggested_category,
                      "message": ("Clips are rendered and ready to download." if auto_approve else
                                  "Drafts are ready for review. Reze has not approved or exported them.")}


def _render_draft_slot(slot: int):
    def run(ctx: StepContext) -> None:
        with session_scope() as s:
            job = s.get(Job, ctx.job_id)
            clips = (job.result or {}).get("clips", [])
            if slot >= len(clips):
                return
            render_id = clips[slot]["render_id"]
            render = s.get(Render, render_id)
            if render.status == "done":
                return
            if render.status == "failed":
                raise RuntimeError(f"draft render {render_id} previously failed: {render.error or 'unknown error'}")
        from app.jobs.render import step_check, step_frame, step_render

        render_ctx = StepContext(job_id=ctx.job_id, target_id=render_id, params=ctx.params,
                                 cancel_event=ctx.cancel_event, _pids=ctx._pids, _progress_cb=ctx._progress_cb)
        step_frame(render_ctx)
        render_ctx.check_cancel()
        step_render(render_ctx)
        render_ctx.check_cancel()
        step_check(render_ctx)
        with session_scope() as s:
            render = s.get(Render, render_id)
            if render.status != "done":
                raise RuntimeError(render.error or f"draft render {render_id} did not pass required render checks")
    return run


def _prepare_drafts_pipeline(params: dict) -> list[Step]:
    count = max(1, min(MAX_AUTO_CLIPS, int(params.get("top_n", 3))))
    analyze = PIPELINES["analyze"](params)
    prepare = Step("prepare_drafts", step_prepare_drafts)
    drafts = [Step(f"draft_render_{i + 1}", _render_draft_slot(i), heavy=True,
                   ram_setting="ffmpeg_render_min_free_ram_gb") for i in range(count)]
    return [*analyze, prepare, *drafts]


PIPELINES["prepare_drafts"] = _prepare_drafts_pipeline


def step_fetch_link(ctx: StepContext) -> None:
    """Autopilot step 1 (target: project): download the pasted link, register it as a source, then queue the clip
    pipeline for it. Resumable: a finished download is not repeated."""
    from app.operator.source_links import display_name, fetch_link

    with session_scope() as s:
        job = s.get(Job, ctx.job_id)
        if (job.result or {}).get("next_job_id"):
            return
        source_id = (job.result or {}).get("source_id")
        project = s.get(Project, ctx.target_id)
        if project is None:
            raise RuntimeError("the project for this link no longer exists")
        pid = project.id
    url = ctx.params["url"]
    if not source_id:  # the same link pasted again: reuse the earlier download instead of fetching it twice
        with session_scope() as s:
            same = (s.query(SourceVideo).filter_by(project_id=pid, rights_note=f"Pasted link: {url}")
                    .order_by(SourceVideo.created_at.desc()).first())
            if same and Path(same.original_path).is_file():
                source_id = same.id
                s.get(Job, ctx.job_id).result = {"source_id": same.id, "url": url, "reused_download": True,
                                                 "title": display_name(same.original_path)}
    if not source_id:
        st = get_settings()
        path, name, size, title = fetch_link(url, storage(), pid, str(Path(st.ffmpeg_path).parent),
                                             progress=ctx.progress, check_cancel=ctx.check_cancel)
        with session_scope() as s:
            src = audit.create(s, SourceVideo(project_id=pid, original_path=path, size_bytes=size,
                                              language_mode=ctx.params.get("language_mode", "auto"),
                                              rights_note=f"Pasted link: {url}"),
                               actor="human", event_type="downloaded_from_link",
                               reason=f"Autopilot downloaded '{title}' from a link the owner pasted")
            source_id = src.id
            s.get(Job, ctx.job_id).result = {"source_id": src.id, "title": title, "url": url}
    from app.jobs.runner import JobRunner
    next_params = {k: v for k, v in ctx.params.items() if k not in ("url", "language_mode")}
    with session_scope() as s:
        active = s.query(Job).filter(Job.target_id == source_id, Job.type == "prepare_drafts",
                                     Job.status.in_(("queued", "running", "waiting"))).first()
        active_id = active.id if active else None
    next_id = active_id or JobRunner.enqueue("prepare_drafts", source_id, params=next_params, resource="gpu")
    with session_scope() as s:
        job = s.get(Job, ctx.job_id)
        job.result = {**(job.result or {}), "next_job_id": next_id}


PIPELINES["fetch_link"] = lambda params: [Step("download", step_fetch_link)]

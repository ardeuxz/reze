"""Render job: clip revision -> 9:16 MP4 with burned captions (FFmpeg + ASS; decision 0001).

render(render_id): frame (face crop position, cached) -> render (heavy: one encode at a time, never beside Whisper)
-> check (ffprobe + EBU R128 loudness). Steps are resumable like every other job.
"""
import re
import subprocess
import time
from pathlib import Path

from app.core.config import get_settings
from app.core.tools import check_ffmpeg
from app.db import audit
from app.db.models import ClipRevision, Project, Render, SourceVideo, Transcript
from app.db.session import session_scope
from app.jobs.pipelines import storage
from app.jobs.runner import PIPELINES, Step, StepContext
from app.schemas.clips import EditDecisionList
from app.schemas.media import TranscriptDoc
from engines.editing.burned_text import OCCUPIED, place, sample_profile
from engines.editing.captions import build_ass
from engines.editing.crop import crop_box, face_center_x, face_model
from engines.ingest import commands, probe
from engines.ingest.run import run_ffmpeg

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _load(render_id: str):
    with session_scope() as s:
        r = s.get(Render, render_id)
        if r is None:
            raise LookupError(f"render {render_id} not found")
        rev = s.get(ClipRevision, r.clip_revision_id)
        edl = EditDecisionList.model_validate(rev.edit_decisions)
        src = s.get(SourceVideo, edl.source_id)
        logo = (s.get(Project, src.project_id).campaign_rules or {}).get("logo")
        return (r.kind, r.clip_id, rev.hook_text, edl, Path(src.original_path), src.sha256, src.width, src.height,
                logo)


def face_cache_rel(clip_id: str, sha: str, edl: EditDecisionList) -> str:
    key = audit.config_hash({"sha": sha, "start": edl.start_s, "end": edl.end_s})[:16]
    return f"clips/{clip_id}/face_{key}.json"


def text_cache_rel(clip_id: str, sha: str, edl: EditDecisionList, crop: tuple) -> str:
    key = audit.config_hash({"sha": sha, "start": edl.start_s, "end": edl.end_s, "crop": list(crop), "v": 3})[:16]
    return f"clips/{clip_id}/text_{key}.json"


def _crop_x(clip_id: str, sha: str, edl: EditDecisionList) -> float | None:
    if edl.crop.mode in ("center", "fit"):
        return 0.5
    if edl.crop.x_center is not None:
        return edl.crop.x_center
    rel = face_cache_rel(clip_id, sha, edl)
    return storage().read_json(rel)["x_center"] if storage().exists(rel) else None  # None: centre


def step_frame(ctx: StepContext) -> None:
    """Face position (for face crops) and burned-in text profile of the crop window; both cached."""
    _, clip_id, _, edl, src, sha, w, h, _ = _load(ctx.target_id)
    fs = storage()
    rel = face_cache_rel(clip_id, sha, edl)
    if edl.crop.mode == "face" and edl.crop.x_center is None and not fs.exists(rel):
        x, hit = face_center_x(src, edl.start_s, edl.end_s, get_settings().data_dir / "models",
                               check_cancel=ctx.check_cancel)
        if face_model(get_settings().data_dir / "models"):  # offline: centre this time, retry face tracking next time
            fs.write_json(rel, {"x_center": x, "face_hit_rate": hit})
    if edl.captions.avoid_burned_text and edl.crop.mode != "fit":
        crop = crop_box(w, h, _crop_x(clip_id, sha, edl))
        trel = text_cache_rel(clip_id, sha, edl, crop)
        if not fs.exists(trel):
            model = face_model(get_settings().data_dir / "models")
            profile = sample_profile(src, edl.start_s, edl.end_s, crop, face_model=model,
                                     check_cancel=ctx.check_cancel)
            profile["face_detection"] = "available" if model else "unavailable; used centred crop"
            if model:
                fs.write_json(trel, profile)
            else:
                fs.write_json(f"renders/{ctx.target_id}/text_profile.json", profile)


def step_render(ctx: StepContext) -> None:
    st, fs = get_settings(), storage()
    kind, clip_id, hook_text, edl, src, sha, w, h, logo = _load(ctx.target_id)
    crop = crop_box(w, h, _crop_x(clip_id, sha, edl))
    trel = text_cache_rel(clip_id, sha, edl, crop)
    offline = f"renders/{ctx.target_id}/text_profile.json"  # written instead of the cache when the face model is missing
    prof = ((fs.read_json(trel) if fs.exists(trel) else fs.read_json(offline) if fs.exists(offline) else {})
            if edl.captions.avoid_burned_text else {})
    placement = place(prof.get("text"), edl.captions.y, 0.12, faces=prof.get("faces"))
    fit = edl.crop.mode == "fit"
    if fit:  # the frame sits mid-screen (16:9 fills 0.34-0.66): title ends just above it, captions below
        frame = min(1.0, 1080 * h / w / 1920) if w and h else 0.316
        top, bottom = (1 - frame) / 2, (1 + frame) / 2
        placement = {"caption_y": round(min(0.9, bottom + 0.1), 3), "caption_free": True, "caption_on_face": False,
                     "hook_top": 0.22, "hook_bottom": round(max(0.12, top - 0.015), 3), "hook_free": True,
                     "hook_on_face": False}
        if logo:  # centred under the frame, like the game logo under a trailer clip; captions move below it
            # The space under the frame is large, so the logo is shown ~1.8x its corner size (Medium: ~32% of the
            # width), at most 14% of the height so the captions still fit below it.
            width = min(logo["width"] * 1.8, 0.6, 0.14 * 1920 / 1080 / logo["aspect"])
            logo = {**logo, "width": round(width, 3), "at": round(bottom + 0.025, 3)}
            placement["caption_y"] = round(min(0.9, max(placement["caption_y"], logo["at"] + logo["width"] *
                                                         logo["aspect"] * 1080 / 1920 + 0.05)), 3)
    elif edl.hook.style == "title":  # creator-native titles sit at the very top, over hair/sky; only footage text moves them
        top = place(prof.get("text"), edl.captions.y, 0.06)
        placement.update(hook_top=top["hook_top"], hook_free=top["hook_free"], hook_on_face=False)
    if logo and not fit:  # the hook sits under a top-corner logo
        logo_bottom = commands.LOGO_TOP + logo["width"] * logo["aspect"] * 1080 / 1920 + 0.012
        placement["hook_top"] = round(min(max(placement["hook_top"], logo_bottom), 0.30), 3)
    out_rel = f"renders/{ctx.target_id}/clip.mp4"
    out_dir = fs.abs_path(out_rel).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    with session_scope() as s:
        t = s.get(Transcript, edl.transcript_id)
        words = TranscriptDoc.model_validate(fs.read_json(t.words_path)).words
    (out_dir / "captions.ass").write_text(
        build_ass(words, edl.start_s, edl.end_s, edl.captions, edl.hook, hook_text,
                  caption_y=placement["caption_y"], hook_top=placement["hook_top"],
                  hook_bottom=placement.get("hook_bottom"),
                  ink={"black": "FFFFFF", "white": "000000"}.get(edl.crop.background) if fit else None),
        encoding="utf-8")
    fs.write_json(f"renders/{ctx.target_id}/placement.json", {**placement, "face_detection": prof.get("face_detection"),
                                                               "text_detected": bool(
        prof.get("text") and max(prof["text"]) >= OCCUPIED)})
    nvenc = check_ffmpeg(st.ffmpeg_path, st.ffprobe_path).nvenc
    t0 = time.time()
    run_ffmpeg(commands.render_clip(st.ffmpeg_path, src, Path("clip.mp4"), edl.start_s, edl.end_s,
                                    crop, kind, nvenc, edl.loudness_lufs, "captions.ass",
                                    fit=fit, logo=logo, background=edl.crop.background,
                                    logo_path=fs.abs_path(logo["ref"]) if logo else None),
               ctx, fs.abs_path(out_rel), cwd=out_dir)
    with session_scope() as s:
        r = s.get(Render, ctx.target_id)
        r.path, r.render_seconds = out_rel, round(time.time() - t0, 2)
        r.size_mb = round(fs.abs_path(out_rel).stat().st_size / 1048576, 2)


def parse_integrated_lufs(ebur128_output: str) -> float | None:
    m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", ebur128_output)
    return float(m[-1]) if m else None  # the last one is the summary


def step_check(ctx: StepContext) -> None:
    st, fs = get_settings(), storage()
    kind, _, _, edl, *_ = _load(ctx.target_id)
    with session_scope() as s:
        out = fs.abs_path(s.get(Render, ctx.target_id).path)
    spec = probe.spec_from_probe(probe.ffprobe(st.ffprobe_path, out), "-", out.stat().st_size)
    lr = subprocess.run(commands.measure_loudness(st.ffmpeg_path, out), capture_output=True, text=True,
                        errors="replace", timeout=300, creationflags=NO_WINDOW)
    lufs = parse_integrated_lufs(lr.stderr)
    want_w, want_h = (1080, 1920) if kind == "final" else (720, 1280)
    want_dur = edl.end_s - edl.start_s
    checks = {
        "resolution": {"ok": (spec.width, spec.height) == (want_w, want_h), "value": f"{spec.width}x{spec.height}",
                       "expected": f"{want_w}x{want_h}"},
        "duration": {"ok": abs(spec.duration_s - want_dur) <= 0.15, "value": spec.duration_s,
                     "expected": round(want_dur, 3)},
        "audio": {"ok": spec.has_audio, "value": spec.audio_codec},
        "fps": {"ok": spec.fps is not None and 23 <= spec.fps <= 61, "value": spec.fps},
        # single-pass loudnorm on short clips lands near the target; outside +-1.5 LU is a warning, not a failure
        "loudness": {"ok": lufs is not None and abs(lufs - edl.loudness_lufs) <= 1.5, "value": lufs,
                     "expected": edl.loudness_lufs, "severity": "warning"},
    }
    prel = f"renders/{ctx.target_id}/placement.json"
    if fs.exists(prel):
        p = fs.read_json(prel)
        checks["caption_placement"] = {
            "ok": p["caption_free"] and p["hook_free"] and not p.get("caption_on_face") and not p.get("hook_on_face"),
            "severity": "warning",
            "value": {k: p.get(k) for k in ("caption_y", "hook_top", "caption_on_face", "hook_on_face")},
            "expected": "clear of text already in the footage and of faces" if p["text_detected"]
                        else "clear of faces (no burned-in text found)"}
        if p.get("face_detection") == "unavailable; used centred crop":
            checks["face_detection"] = {"ok": False, "severity": "warning", "value": "model unavailable",
                                         "expected": "face-aware crop"}
    failed = [k for k, v in checks.items() if not v["ok"] and v.get("severity") != "warning"]
    with session_scope() as s:
        r = s.get(Render, ctx.target_id)
        r.checks, r.duration_s = checks, spec.duration_s
        r.status = "failed" if failed else "done"
        r.error = f"checks failed: {', '.join(failed)}" if failed else None


PIPELINES["render"] = lambda params: [
    Step("frame", step_frame), Step("render", step_render, heavy=True, ram_setting="ffmpeg_render_min_free_ram_gb"),
    Step("check", step_check)]

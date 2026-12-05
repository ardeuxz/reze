"""faster-whisper transcription (decision 0001).

Audio comes from our FFmpeg as a 16 kHz mono WAV and is passed as a NumPy array, which bypasses faster-whisper's PyAV
decoder (incompatible with PyAV >= 15 in faster-whisper 1.2.1).
"""
import gc
import hashlib
import os
import site
import wave
from pathlib import Path
from typing import Callable

import numpy as np

from app.schemas.media import Segment, TranscriptDoc, TranscriptionConfig, Word

# Sample Taglish vocabulary for the 'taglish-prompted' mode (plan R2.5).
TAGLISH_PROMPT = ("Okay guys, so ngayon pag-uusapan natin yung bagong update, kasi marami talagang "
                  "nagtatanong. Sige, let's start, ha.")

_dll_dirs_added = False


def add_cuda_dll_dirs() -> list[str]:
    """Make pip-installed cuBLAS/cuDNN DLLs visible to CTranslate2 on Windows."""
    global _dll_dirs_added
    added = []
    if _dll_dirs_added:
        return added
    for base in set(site.getsitepackages() + [site.getusersitepackages()]):
        nv = Path(base) / "nvidia"
        if not nv.is_dir():
            continue
        for sub in nv.iterdir():
            b = sub / "bin"
            if b.is_dir():
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(str(b))
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")
                added.append(str(b))
    _dll_dirs_added = True
    return added


def initial_prompt_for(mode: str) -> str | None:
    return TAGLISH_PROMPT if mode == "taglish-prompted" else None


def prompt_hash(mode: str) -> str | None:
    p = initial_prompt_for(mode)
    return hashlib.sha256(p.encode("utf-8")).hexdigest() if p else None


def _language(mode: str) -> str | None:
    return {"en": "en", "tl": "tl"}.get(mode)  # auto and taglish-prompted detect the language


SR = 16000


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as wf:
        return wf.getnframes() / wf.getframerate()


def load_wav_range(path: Path, start_s: float, end_s: float) -> np.ndarray:
    """Read only [start_s, end_s) so memory stays flat however long the source is."""
    with wave.open(str(path)) as wf:
        if wf.getframerate() != SR or wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            raise ValueError(f"expected 16 kHz mono 16-bit WAV: {path}")
        a, b = int(start_s * SR), min(int(end_s * SR), wf.getnframes())
        wf.setpos(a)
        raw = wf.readframes(max(0, b - a))
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def plan_chunks(path: Path, chunk_s: float, search_s: float = 15.0) -> list[tuple[float, float]]:
    """Split near every chunk_s at the quietest 0.5 s within +-search_s, so words are not cut in half."""
    total = wav_seconds(path)
    if total <= chunk_s * 1.5:
        return [(0.0, total)]
    cuts = [0.0]
    t = chunk_s
    while t < total - chunk_s * 0.5:
        lo, hi = max(cuts[-1] + 1.0, t - search_s), min(total, t + search_s)
        x = load_wav_range(path, lo, hi)
        win, hop = int(0.5 * SR), int(0.1 * SR)
        if len(x) > win:
            energy = np.array([float(np.sqrt(np.mean(x[i:i + win] ** 2))) for i in range(0, len(x) - win, hop)])
            # Several windows can tie inside one pause: cut in the middle of the quietest stretch, away from words.
            quiet = np.flatnonzero(energy <= energy.min() + 1e-4)
            k = int(quiet[len(quiet) // 2])
            cut = lo + (k * hop + win / 2) / SR
        else:
            cut = t
        cuts.append(round(cut, 3))
        t = cut + chunk_s
    cuts.append(round(total, 3))
    return list(zip(cuts[:-1], cuts[1:]))


def _whisper_factory(cfg: TranscriptionConfig):
    add_cuda_dll_dirs()
    from faster_whisper import WhisperModel
    return WhisperModel(cfg.model, device=cfg.device, compute_type=cfg.compute_type)


def _transcribe_array(model, audio: np.ndarray, offset: float, cfg: TranscriptionConfig, check_cancel) -> dict:
    segments_iter, info = model.transcribe(
        audio, language=_language(cfg.language_mode), task="transcribe", beam_size=cfg.beam_size,
        word_timestamps=True, vad_filter=cfg.vad_filter, condition_on_previous_text=cfg.condition_on_previous_text,
        initial_prompt=initial_prompt_for(cfg.language_mode), hotwords=cfg.hotwords or None)
    words, segs = [], []
    for sg in segments_iter:  # generator: decoding happens here, so cancel is checked per segment
        check_cancel()
        ws = [Word(w=w.word, s=round(w.start + offset, 3), e=round(w.end + offset, 3), p=round(w.probability, 4),
                   low=w.probability < cfg.low_prob_threshold).model_dump() for w in (sg.words or [])]
        segs.append({"start_s": round(sg.start + offset, 3), "end_s": round(sg.end + offset, 3),
                     "text": sg.text.strip(), "n_words": len(ws)})
        words.extend(ws)
    return {"language": info.language, "language_prob": round(info.language_probability, 3),
            "duration_s": round(len(audio) / SR, 3), "words": words, "segments": segs}


def merge_chunks(chunks: list[dict], cfg: TranscriptionConfig) -> TranscriptDoc:
    words: list[Word] = []
    segments: list[Segment] = []
    for ch in chunks:
        k = 0
        for sg in ch["segments"]:
            first = len(words)
            words.extend(Word(**w) for w in ch["words"][k:k + sg["n_words"]])
            k += sg["n_words"]
            seg_words = words[first:]
            segments.append(Segment(
                idx=len(segments), start_s=sg["start_s"], end_s=sg["end_s"], text=sg["text"],
                word_start_idx=first, word_end_idx=len(words),
                avg_prob=round(sum(w.p for w in seg_words) / len(seg_words), 4) if seg_words else None))
    # Language: the one covering the most audio (Taglish sources can flip between chunks).
    by_lang: dict[str, float] = {}
    for ch in chunks:
        by_lang[ch["language"]] = by_lang.get(ch["language"], 0) + ch["duration_s"]
    lang = max(by_lang, key=by_lang.get) if by_lang else None
    prob = max((ch["language_prob"] for ch in chunks if ch["language"] == lang), default=None)
    return TranscriptDoc(language_mode=cfg.language_mode, detected_language=lang, detected_language_prob=prob,
                         words=words, segments=segments)


def transcribe(wav: Path, cfg: TranscriptionConfig, chunk_dir: Path, chunk_s: float, *,
               check_cancel: Callable[[], None] = lambda: None,
               between_chunks: Callable[[], None] = lambda: None,
               progress: Callable[[float], None] = lambda f: None,
               model_factory=_whisper_factory) -> TranscriptDoc:
    """Chunked, checkpointed transcription.

    Each finished chunk is saved to chunk_dir, so a cancel, crash or RAM pause resumes at the next chunk.
    `between_chunks` runs after each saved chunk; it may raise (e.g. NeedRam) to stop and unload the model.
    The chunk plan is saved too, so a resumed run uses exactly the same boundaries.
    """
    import json
    chunk_dir.mkdir(parents=True, exist_ok=True)
    plan_file = chunk_dir / "plan.json"
    if plan_file.is_file():
        plan = [tuple(x) for x in json.loads(plan_file.read_text(encoding="utf-8"))["chunks"]]
    else:
        plan = plan_chunks(wav, chunk_s)
        plan_file.write_text(json.dumps({"chunk_s": chunk_s, "chunks": plan}), encoding="utf-8")
    total = plan[-1][1] or 1.0
    model = None
    results: list[dict] = []
    try:
        for i, (a, b) in enumerate(plan):
            f = chunk_dir / f"chunk_{i:03d}.json"
            if f.is_file():
                results.append(json.loads(f.read_text(encoding="utf-8")))
                continue
            check_cancel()
            if model is None:
                model = model_factory(cfg)
            res = _transcribe_array(model, load_wav_range(wav, a, b), a, cfg, check_cancel)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
            tmp.replace(f)
            results.append(res)
            progress(b / total)
            if i < len(plan) - 1:
                between_chunks()
        return merge_chunks(results, cfg)
    finally:
        del model  # free VRAM and RAM: renders need them later (one heavy task at a time)
        gc.collect()

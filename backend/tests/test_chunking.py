"""Chunked transcription without a GPU: a fake model stands in for Whisper."""
import json
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from app.schemas.media import TranscriptionConfig
from engines.analysis import transcribe as tx

CFG = TranscriptionConfig(model="fake", compute_type="-", device="cpu")


def write_wav(path, seconds, quiet_at=()):
    """Tone everywhere except 1 s silences centred on `quiet_at`."""
    t = np.arange(int(seconds * tx.SR)) / tx.SR
    x = 0.3 * np.sin(2 * np.pi * 220 * t)
    for q in quiet_at:
        x[int((q - 0.5) * tx.SR):int((q + 0.5) * tx.SR)] = 0
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(tx.SR)
        wf.writeframes((x * 32767).astype(np.int16).tobytes())


class FakeModel:
    """One segment per chunk with two words at chunk-relative times 1-2 s and 2-3 s."""
    calls = 0

    def transcribe(self, audio, **kw):
        FakeModel.calls += 1
        w = [SimpleNamespace(word=" hello", start=1.0, end=2.0, probability=0.9),
             SimpleNamespace(word=" there.", start=2.0, end=3.0, probability=0.4)]
        seg = SimpleNamespace(start=1.0, end=3.0, text=" hello there.", words=w)
        return iter([seg]), SimpleNamespace(language="en", language_probability=0.97)


@pytest.fixture(autouse=True)
def _reset():
    FakeModel.calls = 0


def test_short_audio_is_one_chunk(tmp_path):
    p = tmp_path / "a.wav"
    write_wav(p, 30)
    assert tx.plan_chunks(p, chunk_s=60) == [(0.0, 30.0)]


def test_cuts_land_in_the_quiet_part_near_each_boundary(tmp_path):
    p = tmp_path / "a.wav"
    write_wav(p, 200, quiet_at=(58.0, 121.0))
    plan = tx.plan_chunks(p, chunk_s=60, search_s=5)
    assert len(plan) == 3
    assert abs(plan[0][1] - 58.0) < 0.3 and abs(plan[1][1] - 121.0) < 0.3
    assert plan[-1][1] == 200.0 and all(a < b for a, b in plan)


def test_chunks_are_offset_merged_and_flag_low_probability(tmp_path):
    p = tmp_path / "a.wav"
    write_wav(p, 200, quiet_at=(58.0, 121.0))
    doc = tx.transcribe(p, CFG, tmp_path / "chunks", 60, model_factory=lambda c: FakeModel())
    assert [round(w.s, 1) for w in doc.words][::2] == [1.0, 59.0, 122.0]  # chunk-relative 1 s + chunk start
    assert [s.word_start_idx for s in doc.segments] == [0, 2, 4] and doc.segments[-1].word_end_idx == 6
    assert [w.low for w in doc.words[:2]] == [False, True]
    assert doc.detected_language == "en"


def test_pause_between_chunks_resumes_without_redoing_saved_chunks(tmp_path):
    p = tmp_path / "a.wav"
    write_wav(p, 200, quiet_at=(58.0, 121.0))
    cdir = tmp_path / "chunks"

    class Pause(Exception):
        pass

    def pause_after_first():
        raise Pause()

    with pytest.raises(Pause):
        tx.transcribe(p, CFG, cdir, 60, between_chunks=pause_after_first, model_factory=lambda c: FakeModel())
    assert FakeModel.calls == 1 and (cdir / "chunk_000.json").is_file()
    plan_before = json.loads((cdir / "plan.json").read_text())
    doc = tx.transcribe(p, CFG, cdir, 999, model_factory=lambda c: FakeModel())  # different chunk_s on resume
    assert FakeModel.calls == 3  # only chunks 2 and 3 were transcribed
    assert json.loads((cdir / "plan.json").read_text()) == plan_before  # saved plan reused
    assert len(doc.words) == 6


def test_model_is_not_loaded_when_every_chunk_is_cached(tmp_path):
    p = tmp_path / "a.wav"
    write_wav(p, 30)
    cdir = tmp_path / "chunks"
    tx.transcribe(p, CFG, cdir, 60, model_factory=lambda c: FakeModel())

    def boom(c):
        raise AssertionError("model loaded although everything was cached")

    assert len(tx.transcribe(p, CFG, cdir, 60, model_factory=boom).words) == 2


def test_language_is_the_one_covering_most_audio():
    chunks = [{"language": "tl", "language_prob": 0.9, "duration_s": 600, "words": [], "segments": []},
              {"language": "en", "language_prob": 0.8, "duration_s": 100, "words": [], "segments": []}]
    assert tx.merge_chunks(chunks, CFG).detected_language == "tl"

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.jobs.render import parse_integrated_lufs
from app.schemas.clips import Captions, EditDecisionList, Hook
from app.schemas.media import Word
from engines.editing.captions import build_ass, chunk_words, ts
from engines.editing.crop import crop_box
from tests.test_api import client, seeded  # noqa: F401  (fixtures)


def w(text, s, e):
    return Word(w=" " + text, s=s, e=e, p=0.9)


def test_crop_box_16x9_follows_face_and_stays_inside():
    assert crop_box(1920, 1080, 0.5) == (606, 1080, 657, 0)
    assert crop_box(1920, 1080, None) == crop_box(1920, 1080, 0.5)
    assert crop_box(1920, 1080, 0.0)[2] == 0                      # clamped left
    w_, h_, x, y = crop_box(1920, 1080, 1.0)
    assert x + w_ == 1920 - 1920 % 2 or x + w_ <= 1920             # clamped right
    assert crop_box(1080, 1920, 0.3) == (1080, 1920, 0, 0)         # already 9:16: untouched
    cw, ch, cx, cy = crop_box(1080, 2400, None)                    # taller than 9:16: crop top/bottom, centred
    assert (cw, ch, cx) == (1080, 1920, 0) and cy == 240


def test_chunks_break_on_size_pause_and_sentence_end():
    words = [w("so", 0, .2), w("here", .2, .4), w("is", .4, .5), w("the", .5, .6), w("deal.", .6, .9),
             w("after", 2.0, 2.2), w("pause", 2.2, 2.5)]
    assert [[x.w.strip() for x in c] for c in chunk_words(words, 3)] == [
        ["so", "here", "is"], ["the", "deal."], ["after", "pause"]]


def test_ass_is_relative_to_clip_start_highlights_and_escapes():
    words = [w("{hi}", 10.0, 10.4), w("there", 10.4, 10.9)]
    ass = build_ass(words, 10.0, 12.0, Captions(), Hook(), "My hook")
    assert "Dialogue: 1,0:00:00.00,0:00:02.00,Hook" in ass       # hook capped at clip length
    lines = [l for l in ass.splitlines() if l.startswith("Dialogue: 0")]
    assert len(lines) == 2 and lines[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.40")
    assert "(HI)" in lines[0] and "{hi}" not in ass               # user braces cannot inject ASS tags
    assert "\\c&H00F08CA6" in lines[1]                            # #A68CF0 as ASS BGR
    assert ts(3725.456) == "1:02:05.46"


@pytest.mark.parametrize("stream,size", [
    ({"side_data_list": [{"side_data_type": "Display Matrix", "rotation": -90}]}, (1080, 1920)),  # phone portrait
    ({"tags": {"rotate": "90"}}, (1080, 1920)),                                                    # older FFmpeg tag
    ({"side_data_list": [{"rotation": 180}]}, (1920, 1080)),                                       # upside down
    ({}, (1920, 1080)),
])
def test_probe_reports_displayed_size_for_rotated_video(stream, size):
    from engines.ingest.probe import spec_from_probe
    probe = {"format": {"duration": "10"}, "streams": [
        {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080, "avg_frame_rate": "30/1",
         **stream}, {"codec_type": "audio", "codec_name": "aac"}]}
    spec = spec_from_probe(probe, "x", 1)
    assert (spec.width, spec.height) == size and spec.schema_version == 2


def test_line_breaks_in_hook_cannot_break_the_caption_file():
    ass = build_ass([], 0, 5, Captions(), Hook(), "Wait for it\nDialogue: 0,0:00:00.00,0:00:09.00,Cap,,0,0,0,,X")
    events = [l for l in ass.splitlines() if l.startswith("Dialogue")]
    assert len(events) == 1 and "Wait for it Dialogue" in events[0]


def test_lufs_parser_takes_the_summary_value():
    out = "t: 1.0 M: -20.0 S: -21 I: -19.2 LUFS LRA: 0\n...Summary:\n  Integrated loudness:\n    I:         -14.3 LUFS"
    assert parse_integrated_lufs(out) == -14.3 and parse_integrated_lufs("nothing") is None


@pytest.mark.parametrize("start,end", [(5, 5.5), (0, 400)])
def test_edl_rejects_too_short_and_too_long(start, end):
    with pytest.raises(ValueError):
        EditDecisionList(source_id="s", transcript_id="t", start_s=start, end_s=end)


def test_clip_revisions_are_immutable_and_api_flow(client, seeded, db):
    pid, _ = seeded
    cand = client.get(f"/api/v1/projects/{pid}/candidates").json()[0]
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    assert client.post(f"/api/v1/candidates/{cand['id']}/clip").json()["id"] == clip["id"]  # idempotent
    rev1 = clip["current_revision"]
    assert rev1["revision_no"] == 1 and rev1["hook_text"]
    best = max((h for h in cand["hooks"] if h["score"] is not None), key=lambda h: h["score"])
    assert rev1["hook_text"] == best["text"]  # no hook chosen: the best-scored one, not whatever row comes first
    assert rev1["edit_decisions"]["start_s"] == cand["effective_start_s"]

    r = client.post(f"/api/v1/clips/{clip['id']}/revisions",
                    json={"changes": {"captions": {"y": 0.7}}, "note": "lower captions"}).json()
    assert r["current_revision"]["revision_no"] == 2
    assert r["current_revision"]["edit_decisions"]["captions"]["y"] == 0.7
    assert r["current_revision"]["edit_decisions"]["captions"]["words_per_line"] == 3  # merged, not replaced
    assert r["revisions"][0]["edit_decisions"]["captions"]["y"] == 0.62               # old revision untouched
    same = client.post(f"/api/v1/clips/{clip['id']}/revisions", json={"changes": {"captions": {"y": 0.7}}})
    assert same.status_code == 409
    too_long = client.post(f"/api/v1/clips/{clip['id']}/revisions", json={"changes": {"end_s": 99999}})
    assert too_long.status_code == 422 and too_long.json()["code"] == "invalid_edit"
    dur = client.get(f"/api/v1/sources/{cand['source_id']}").json()["duration_s"]
    past_end = client.post(f"/api/v1/clips/{clip['id']}/revisions",
                           json={"changes": {"start_s": dur - 20, "end_s": dur + 5}})
    assert past_end.status_code == 400 and past_end.json()["code"] == "invalid_times"
    assert client.post(f"/api/v1/clips/{clip['id']}/revisions",
                       json={"changes": {"source_id": "x"}}).json()["code"] == "immutable_field"

    with db.connect() as conn:
        with pytest.raises((IntegrityError, OperationalError), match="immutable"):
            conn.execute(text("UPDATE clip_revisions SET note='x'"))
        with pytest.raises((IntegrityError, OperationalError), match="immutable"):
            conn.execute(text("DELETE FROM clip_revisions"))

    job1 = client.post(f"/api/v1/clips/{clip['id']}/render", json={"kind": "draft"}).json()
    job2 = client.post(f"/api/v1/clips/{clip['id']}/render", json={"kind": "draft"}).json()
    assert job1["id"] == job2["id"] and job1["status"] == "queued"   # same revision + kind: no duplicate render
    assert client.get(f"/api/v1/renders/{job1['id']}/file").status_code == 409

    # Render jobs target a render, not a source: names and the companion line must still resolve.
    jobs = client.get("/api/v1/jobs").json()
    assert next(j for j in jobs if j["id"] == job1["job_id"])["source_name"] == "my clip.mp4"
    from app.core.ids import utcnow
    from app.db.models import Job
    from app.db.session import session_scope
    with session_scope() as s:
        j = s.get(Job, job1["job_id"])
        j.status, j.finished_at = "done", utcnow()
    st = client.get("/api/v1/companion/status").json()
    assert st["state"] == "done" and "rendered" in st["line"] and "my clip.mp4" in st["line"]

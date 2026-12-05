from app.db.models import Job, Project, Render
from app.db.session import session_scope
from engines.intelligence.niche import NICHES, detect_niche, niche_profile, niche_style
from engines.intelligence.profile import load_profile
from tests.test_api import client, seeded  # noqa: F401


def test_detects_niches_from_transcript_and_title():
    biz = "If you want to make money you need a business that makes profit. I invested my income in stocks " * 5
    assert detect_niche(biz)["niche"] == "business"
    game = "bro that headshot was insane, chat look at this clutch, ranked match gg " * 5
    assert detect_niche(game)["niche"] == "gaming"
    edu = "The reason this happens is science. Here is the fact: your brain and body learn because of research " * 5
    assert detect_niche(edu)["niche"] == "education"
    assert detect_niche("so yeah we were just talking about stuff", title="Fortnite ranked clutch")["niche"] == "gaming"
    plain = detect_niche("well I think that it is what it is and that is that")
    assert plain["niche"] == "podcast" and plain["confidence"] == 0.0  # no evidence: the talk-style default


def test_niche_profile_sets_lengths_and_keeps_base_profile():
    base = load_profile("default")
    g = niche_profile(base, "gaming")
    assert g["targets"]["punchline"]["max_s"] == NICHES["gaming"]["lengths"]["punchline"][2]
    assert base["targets"]["punchline"]["max_s"] == 25  # the YAML profile is untouched
    assert niche_profile(base, None) is base and niche_style("nope") is None
    assert niche_style("education")["caption_style"] == "background"


def test_phrase_checks_match_whole_words_and_ignore_punctuation(client, seeded):
    pid, sid = seeded
    cand = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    client.post(f"/api/v1/clips/{clip['id']}/revisions", json={"hook_text": "Guaranteed, results! I had fun"})
    client.put(f"/api/v1/projects/{pid}/campaign-rules",
               json={"required_phrases": ["ad"], "prohibited_phrases": ["guaranteed results"]})
    findings = client.post(f"/api/v1/clips/{clip['id']}/compliance/check").json()["findings"]
    by = {f["text"]: f["passed"] for f in findings if "text" in f}
    assert by["ad"] is False  # "had" is not "ad"
    assert by["guaranteed results"] is False  # the comma does not hide the prohibited phrase


def test_draft_export_is_blocked_by_campaign_rules(client, seeded, settings):
    pid, sid = seeded
    cand = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    render = client.post(f"/api/v1/clips/{clip['id']}/render", json={"kind": "draft"}).json()
    with session_scope() as s:
        r = s.get(Render, render["id"])
        r.status, r.path = "done", f"renders/{r.id}/clip.mp4"
    (settings.data_dir / "renders" / render["id"]).mkdir(parents=True)
    (settings.data_dir / "renders" / render["id"] / "clip.mp4").write_bytes(b"x")
    client.put(f"/api/v1/projects/{pid}/campaign-rules", json={"prohibited_phrases": ["guaranteed"]})
    blocked = client.get(f"/api/v1/renders/{render['id']}/export")
    assert blocked.status_code == 409 and blocked.json()["code"] == "compliance_review_required"


def test_autopilot_starts_from_imported_video_and_lists_the_run(client, seeded):
    pid, sid = seeded
    bad = client.post("/api/v1/autopilot", json={"url": "https://localhost/video", "clips": 3})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_link"
    both = client.post("/api/v1/autopilot", json={"url": "https://example.com/a", "source_id": sid})
    assert both.status_code == 422
    r = client.post("/api/v1/autopilot", json={"source_id": sid, "clips": 7, "niche": "business"})
    assert r.status_code == 202, r.text
    with session_scope() as s:
        job = s.get(Job, r.json()["job_id"])
        assert job.type == "prepare_drafts"
        assert job.params["top_n"] == 7 and job.params["niche"] == "business"
        assert job.params["kind"] == "final" and job.params["auto_approve"] is True
    again = client.post("/api/v1/autopilot", json={"source_id": sid})
    assert again.json()["reused"] and again.json()["job_id"] == r.json()["job_id"]
    runs = client.get("/api/v1/autopilot/runs").json()
    assert runs[0]["id"] == r.json()["job_id"] and runs[0]["source_id"] == sid and runs[0]["stage"] == "Queued"


def test_autopilot_link_goes_to_the_autopilot_project(client, monkeypatch):
    import app.api.autopilot as ap
    monkeypatch.setattr(ap, "_validate_url", lambda u: u)  # no DNS in tests
    r = client.post("/api/v1/autopilot", json={"url": "https://www.youtube.com/watch?v=abc", "clips": 4})
    assert r.status_code == 202, r.text
    twice = client.post("/api/v1/autopilot", json={"url": " https://www.youtube.com/watch?v=abc ", "clips": 4})
    assert twice.json()["reused"] and twice.json()["job_id"] == r.json()["job_id"]  # double click = one download
    with session_scope() as s:
        job = s.get(Job, r.json()["job_id"])
        assert job.type == "fetch_link" and job.params["url"].endswith("abc")
        assert s.get(Project, job.target_id).name == "Autopilot"
    run = client.get("/api/v1/autopilot/runs").json()[0]
    assert run["type"] == "fetch_link" and run["url"].endswith("abc")
    assert client.get("/api/v1/autopilot/niches").json()[0]["id"] in NICHES


def test_playlist_links_are_refused_before_any_download(tmp_path, monkeypatch):
    import pytest
    import yt_dlp
    from app.core.storage import LocalStorage
    from app.operator import source_links

    downloads = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False, process=True):
            downloads.append(download)
            return {"_type": "playlist", "entries": []}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(source_links, "_validate_url", lambda u: u)
    with pytest.raises(ValueError, match="not a playlist"):
        source_links.fetch_link("https://www.youtube.com/playlist?list=x", LocalStorage(tmp_path), "p", None)
    assert downloads == [False]  # only the look-ahead ran


def test_display_name_strips_only_reze_ids():
    from app.operator.source_links import display_name
    assert display_name(r"C:\data\uploads\p\0123456789abcdef0123456789abcdef_My Talk.mp4") == "My Talk"
    assert display_name(r"C:\samples\podcast_en_01.mp4") == "podcast_en_01"


def test_hooks_on_screen_skip_swearing_and_one_word_lines():
    from app.jobs.pipelines import _good_hook
    assert _good_hook("Number six thing I wish I knew")
    assert not _good_hook("Why?") and not _good_hook("How can I take a fucking risk?")
    assert _good_hook("Assume nothing about the market")  # "ass" only as a whole word


def test_title_hook_stays_for_the_whole_clip():
    from app.schemas.clips import Captions, Hook
    from engines.editing.captions import build_ass
    ass = build_ass([], 10.0, 40.0, Captions(), Hook(style="title"), "Money comes second")
    assert "Dialogue: 1,0:00:00.00,0:00:30.00,Title,,0,0,0,,Money comes second" in ass
    assert ",Hook,,0,0,0,,Money" in build_ass([], 10.0, 40.0, Captions(), Hook(), "Money")  # box: first seconds only
    assert NICHES["business"]["style"]["hook_style"] == "title"


def test_hook_ideas_offer_a_whole_short_line_and_skip_sign_offs():
    from engines.intelligence.moments import Sentence, _hooks
    from app.jobs.pipelines import _good_hook
    S = lambda t: Sentence(0, 1, 0, 1, t, 0.9, t.endswith("?"), True)
    sents = [S("So what I want to talk about today is something that a lot of people get wrong every single day"),
             S("Money comes second to your discipline."),
             S("If you guys enjoyed this video make sure you subscribe")]
    texts = [h.text for h in _hooks(sents, load_profile("default"))]
    assert "Money comes second to your discipline." in texts
    assert not any("subscribe" in t for t in texts)
    assert not _good_hook("So what I want to talk about today is something that a…")


def test_titles_skip_swears_and_offer_closing_clauses():
    from engines.intelligence.moments import Sentence, _title_lines
    S = lambda t: Sentence(0, 1, 0, 1, t, 0.9, t.endswith("?"), True)
    assert _title_lines(S("How can I take a fucking risk?")) == []
    long = S("And this is something that I think even today I struggle with where whenever you have an idea, "
             "you need to act on it immediately.")
    assert _title_lines(long) == ["You need to act on it immediately."]


def test_written_hooks_are_grounded_in_the_clip_and_niche_aware():
    from engines.intelligence.hook_writer import write_hooks
    biz = write_hooks(["Number six thing that I wish someone told me back when I started making money."], "business")
    assert biz[0].text == "Money lesson #6 most people skip" and biz[0].evidence.lower() == "number six"
    assert any(h.pattern == "regret" for h in biz)
    plain = write_hooks(["We went to the store and bought some bread."], "business")
    assert not any(h.pattern in ("list", "mistake", "contrarian") for h in plain)  # nothing in the clip to back them
    assert write_hooks(["bro look at this", "no way he hit that"], "gaming")[0].text == "Wait for it"


def test_keep_original_frame_renders_on_a_blurred_fill(client, seeded):
    from engines.ingest.commands import render_clip
    from pathlib import Path
    vf = render_clip(Path("ffmpeg"), Path("in.mp4"), Path("o.mp4"), 0, 5, (608, 1080, 656, 0), "final", False,
                     -14, "c.ass", fit=True)
    vf = vf[vf.index("-vf") + 1]
    assert "boxblur" in vf and "overlay=(W-w)/2:(H-h)/2" in vf and "crop=608" not in vf
    pid, sid = seeded
    r = client.post("/api/v1/autopilot", json={"source_id": sid, "framing": "fit"})
    with session_scope() as s:
        assert s.get(Job, r.json()["job_id"]).params["framing"] == "fit"
    assert client.post("/api/v1/autopilot", json={"source_id": sid, "framing": "stretch"}).status_code == 422


def test_hook_shapes_spot_the_same_template():
    from app.jobs.pipelines import _hook_shape
    assert _hook_shape("Most people get money wrong") == _hook_shape("Most people get trading wrong")
    assert _hook_shape("Money lesson #6 most people skip") == _hook_shape("Income lesson #4 most people skip")
    assert _hook_shape("Wait for it") != _hook_shape("Most people get money wrong")


def test_burned_captions_mask_swearing():
    from engines.editing.captions import _clean
    assert _clean("fucking water", False) == "f*ck*ng water"
    assert _clean("assume the class is damn good", True) == "ASSUME THE CLASS IS D*MN GOOD"


def test_renders_say_when_export_is_blocked(client, seeded, settings):
    pid, sid = seeded
    cand = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    render = client.post(f"/api/v1/clips/{clip['id']}/render", json={"kind": "draft"}).json()
    with session_scope() as s:
        r = s.get(Render, render["id"])
        r.status, r.path = "done", f"renders/{r.id}/clip.mp4"
    (settings.data_dir / "renders" / render["id"]).mkdir(parents=True)
    (settings.data_dir / "renders" / render["id"] / "clip.mp4").write_bytes(b"x")
    flag = lambda: client.get(f"/api/v1/clips/{clip['id']}").json()["renders"][0]["exportable"]
    assert flag() is True  # no campaign rules: a draft may be exported
    client.put(f"/api/v1/projects/{pid}/campaign-rules", json={"manual_checks": ["Must feature Kestrel"]})
    assert flag() is False  # the UI hides MP4/Pack instead of downloading a 409 error as a file


def test_campaign_logo_upload_placement_and_render(client, seeded):
    import cv2
    import numpy as np
    from pathlib import Path
    from engines.ingest.commands import render_clip
    pid, sid = seeded
    assert client.post(f"/api/v1/projects/{pid}/logo", content=b"not an image").status_code == 400
    img = np.zeros((40, 100, 4), np.uint8)
    img[..., 2] = img[..., 3] = 255  # red, opaque
    up = client.post(f"/api/v1/projects/{pid}/logo", content=cv2.imencode(".png", img)[1].tobytes()).json()
    assert up["logo"]["aspect"] == 0.4 and up["logo"]["corner"] == "top-right" and up["conflict"] is None
    padded = np.zeros((400, 400, 4), np.uint8)
    padded[100:140, 50:150] = img  # a 100x40 logo inside transparent padding
    assert client.post(f"/api/v1/projects/{pid}/logo",
                       content=cv2.imencode(".png", padded)[1].tobytes()).json()["logo"]["aspect"] == 0.4  # trimmed
    assert client.get(f"/api/v1/projects/{pid}/logo/file").headers["content-type"] == "image/png"
    assert client.patch(f"/api/v1/projects/{pid}/logo", json={"corner": "top-left", "width": 0.25,
                                                                 "opacity": 0.7}).json()["logo"]["corner"] == "top-left"
    assert client.patch(f"/api/v1/projects/{pid}/logo", json={"corner": "middle"}).status_code == 422

    # Saving the rules keeps the logo; a brief that bans logos is flagged on the clip and the run.
    client.put(f"/api/v1/projects/{pid}/campaign-rules", json={"manual_checks": ["Logos of any kind are not allowed"]})
    state = client.get(f"/api/v1/projects/{pid}/logo").json()
    assert state["logo"]["width"] == 0.25 and state["conflict"] == "Logos of any kind are not allowed"
    cand = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    clip = client.post(f"/api/v1/candidates/{cand['id']}/clip").json()
    findings = client.post(f"/api/v1/clips/{clip['id']}/compliance/check").json()["findings"]
    assert any(f["kind"] == "logo_conflict" and f["passed"] is False for f in findings)

    # A new logo means a new render, but not a new compliance review (the rules hash ignores the logo).
    from app.api.clips import _rules_hash, render_hash
    with session_scope() as s:
        rules = dict(s.get(Project, pid).campaign_rules)
    assert _rules_hash(rules) == _rules_hash({k: v for k, v in rules.items() if k != "logo"})
    assert render_hash("r", "final", rules) != render_hash("r", "final", {})
    assert client.delete(f"/api/v1/projects/{pid}/logo").json() == {"logo": None, "conflict": None}

    cmd = render_clip(Path("ffmpeg"), Path("in.mp4"), Path("o.mp4"), 0, 5, (608, 1080, 656, 0), "draft", False,
                      -14, "c.ass", logo=rules["logo"], logo_path=Path("logo.png"))
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "-vf" not in cmd and cmd[cmd.index("-loop") + 3] == "logo.png" and "0:a?" in cmd
    assert "scale=180:-2" in graph and "aa=0.70" in graph and "overlay=29:77" in graph  # 720p draft, top-left
    assert graph.endswith("ass=c.ass:original_size=1080x1920[v]")


def test_hooks_follow_campaign_rules_and_gaming_gets_hype():
    from app.jobs.pipelines import pick_hook
    own = [("Most people get this game wrong", "heuristic")]
    rules = {"required_phrases": ["STRANGER THAN HEAVEN", "#ad"], "prohibited_phrases": ["insane"]}
    text, source = pick_hook(own, niche="podcast", rules=rules, subject="Campaign", speech="look at this", used=set(),
                             key="c1")
    assert source == "hype" and "STRANGER THAN HEAVEN" in text and "insane" not in text  # the missing phrase, not #ad
    said = pick_hook(own, niche="podcast", rules=rules, subject=None, speech="stranger than heaven looks good",
                     used=set(), key="c1")
    assert said == own[0]  # the clip already says it: its own hook stays
    a = pick_hook([], niche="gaming", rules={}, subject=None, speech="", used=set(), key="c1")
    b = pick_hook([], niche="gaming", rules={}, subject=None, speech="", used={__import__(
        "app.jobs.pipelines").jobs.pipelines._hook_shape(a[0])}, key="c1")
    assert a[1] == b[1] == "hype" and a[0] != b[0]  # silent trailers still get a line; no repeats in a batch
    brief = {"manual_checks": ["Official footage only", "\"Can't wait to explore 1943 Osaka in STRANGER THAN HEAVEN\"",
                               "“Can't wait to be a badass showman in STRANGER THAN HEAVEN.”"]}
    picked = {pick_hook(own, niche="news", rules=brief, subject=None, speech="", used=set(), key=k) for k in "abcdef"}
    assert picked == {("Can't wait to explore 1943 Osaka in STRANGER THAN HEAVEN", "brief"),
                      ("Can't wait to be a badass showman in STRANGER THAN HEAVEN.", "brief")}  # word for word, rotated


def test_keep_frame_on_black_or_white(client, seeded):
    from pathlib import Path
    from engines.editing.captions import build_ass
    from engines.ingest.commands import render_clip
    from app.schemas.clips import Captions, Hook
    cmd = render_clip(Path("ffmpeg"), Path("in.mp4"), Path("o.mp4"), 0, 5, (608, 1080, 656, 0), "final", False,
                      -14, "c.ass", fit=True, background="white",
                      logo={"corner": "top-right", "width": 0.2, "opacity": 1.0, "aspect": 0.5, "at": 0.68},
                      logo_path=Path("logo.png"))
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=white" in graph and "boxblur" not in graph
    assert "overlay=(W-w)/2:1306" in graph  # the logo is centred under the frame
    ass = build_ass([], 0, 5, Captions(), Hook(style="title"), "Hype line", hook_bottom=0.33, ink="000000")
    assert r"\an2\pos(540,634)}Hype line" in ass and "Style: Title,Arial,54,&H00000000" in ass

    # Projects: approving a moment builds the clip in the chosen frame and queues the 1080p final, campaign or not.
    pid, sid = seeded
    client.put(f"/api/v1/projects/{pid}/campaign-rules", json={"manual_checks": ["Must feature the game"]})
    cand = client.get(f"/api/v1/projects/{pid}/candidates?source_id={sid}").json()[0]
    r = client.post(f"/api/v1/candidates/{cand['id']}/approve-and-render",
                    json={"note": "looks good", "framing": "fit", "background": "black"})
    assert r.status_code == 202 and r.json()["render"]["kind"] == "final" and r.json()["compliance_status"] == "approved"
    clip = client.get(f"/api/v1/clips/{r.json()['clip_id']}").json()
    edl = clip["current_revision"]["edit_decisions"]
    assert edl["crop"] == {**edl["crop"], "mode": "fit", "background": "black"} and edl["hook"]["style"] == "title"

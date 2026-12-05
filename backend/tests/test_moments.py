from app.schemas.media import CampaignHints, TranscriptDoc, Word
from engines.intelligence.moments import discover, split_sentences
from engines.intelligence.profile import load_profile
from engines.intelligence.visual_moments import rank_activity_windows

PROF = load_profile("default")


def test_visual_only_windows_are_bounded_and_non_overlapping():
    samples = [(i * 0.5, 30.0 if 20 <= i < 40 else 4.0) for i in range(240)]
    windows = rank_activity_windows(samples, duration_s=120, min_s=10, max_s=15, limit=3)
    assert windows and all(10 <= w.end_s - w.start_s <= 15 for w in windows)
    assert all(w.score <= 100 for w in windows)
    assert all(a.end_s <= b.start_s or b.end_s <= a.start_s
               for i, a in enumerate(windows) for b in windows[i + 1:])

LINES = [
    "Why do most people never save money?",
    "Because nobody teaches you how compound interest actually works.",
    "I learned this the hard way when I was twenty five.",
    "I had three credit cards and zero savings.",
    "And honestly it was the worst year of my life.",
    "So here is what changed everything for me.",
    "I started putting ten percent of every paycheck away first.",
    "Not what was left over, the first ten percent.",
    "Within two years I had six months of expenses saved.",
    "That is the secret nobody tells you about money.",
]


def make_doc(lines, repeat=6, wps=2.8, gap=0.4, prob=0.95, low_every=0):
    words, t, k = [], 0.0, 0
    for _ in range(repeat):
        for line in lines:
            toks = line.split()
            for n, tok in enumerate(toks):
                d = 1 / wps
                text = (" " if words else "") + tok
                low = bool(low_every) and k % low_every == 0
                words.append(Word(w=text, s=round(t, 3), e=round(t + d * 0.9, 3), p=0.3 if low else prob, low=low))
                t += d
                k += 1
            t += gap
    return TranscriptDoc(language_mode="en", detected_language="en", detected_language_prob=0.99, words=words,
                         segments=[])


def test_sentences_split_on_punctuation_and_pauses():
    doc = make_doc(["one two three.", "four five six"], repeat=1, gap=1.0)
    sents = split_sentences(doc.words, gap_s=0.7)
    assert [s.text for s in sents] == ["one two three.", "four five six"]


def test_pause_inside_a_phrase_is_not_a_clean_start():
    # Real case from podcast_en_01: "...whats comes to your mind? Let | me ask you two, ..."
    doc = make_doc(["Welcome back to the show today.", "Let", "me ask you two, what comes to mind?"],
                   repeat=1, gap=1.0)
    sents = split_sentences(doc.words, gap_s=0.7)
    assert [s.clean_start for s in sents] == [True, True, False]


def test_no_candidate_starts_mid_phrase():
    lines = [l if n % 3 else l.replace("Why do", "So, let") for n, l in enumerate(LINES)]
    lines = ["Let"] + [lines[0][0].lower() + lines[0][1:]] + lines[1:]
    res = discover(make_doc(lines, gap=0.8), PROF)
    for c in res.candidates:
        assert not c.evidence[0].quote[:1].islower(), c.evidence[0].quote


def test_long_transcript_gives_at_least_five_non_overlapping_candidates_per_rules():
    res = discover(make_doc(LINES), PROF)
    assert len(res.candidates) >= 5
    for target in ("punchline", "segment"):
        spans = [(c.start_s, c.end_s) for c in res.candidates if c.target == target]
        for a in range(len(spans)):
            for b in range(a + 1, len(spans)):
                inter = max(0, min(spans[a][1], spans[b][1]) - max(spans[a][0], spans[b][0]))
                assert inter / min(spans[a][1] - spans[a][0], spans[b][1] - spans[b][0]) <= PROF["max_overlap"] + 1e-6
    scores = [c.score_total for c in res.candidates]
    assert scores == sorted(scores, reverse=True)


def test_candidates_are_explained_and_bounded():
    res = discover(make_doc(LINES), PROF)
    for c in res.candidates:
        tgt = PROF["targets"][c.target]
        assert tgt["min_s"] - 0.1 <= c.end_s - c.start_s <= tgt["max_s"] + 1
        assert c.selection_rationale and c.hooks and c.evidence
        assert c.evidence[0].role == "hook"
        assert 0 <= c.score_total <= 100 and 0 < c.confidence <= 1


def test_windows_start_on_sentence_starts_not_on_weak_openers_when_avoidable():
    res = discover(make_doc(LINES), PROF)
    best = res.candidates[0]
    assert not best.evidence[0].quote.lower().startswith(("and ", "so ", "because "))


def test_sparse_speech_is_flagged_not_crashing():
    doc = make_doc(["okay here we go.", "wow."], repeat=2)
    res = discover(doc, PROF, media_duration_s=600)
    assert any("not enough speech evidence" in n for n in res.notes)
    assert all(c.confidence <= 0.4 for c in res.candidates)


def test_empty_transcript():
    doc = TranscriptDoc(language_mode="auto", detected_language=None, detected_language_prob=None, words=[],
                        segments=[])
    res = discover(doc, PROF)
    assert res.candidates == [] and res.notes


def test_low_confidence_words_lower_confidence_and_are_reported():
    clean = discover(make_doc(LINES), PROF).candidates[0]
    noisy = discover(make_doc(LINES, low_every=8), PROF).candidates[0]
    assert noisy.confidence < clean.confidence
    assert any("low transcript confidence" in w for w in noisy.weaknesses)


def test_campaign_terms_raise_matching_windows():
    base = discover(make_doc(LINES), PROF)
    boosted = discover(make_doc(LINES), PROF, CampaignHints(keywords=["compound interest"]))
    assert max(c.feature_scores["campaign"] for c in boosted.candidates) == 1.0
    assert max(c.score_total for c in boosted.candidates) >= max(c.score_total for c in base.candidates)

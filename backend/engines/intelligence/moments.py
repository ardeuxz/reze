"""Heuristic moment discovery (plan section 7, skill C). No model, deterministic, explainable.

1. Split words into sentences (punctuation or a pause).
2. For each target length, every run of whole sentences that fits [min_s, max_s] is a window.
3. Score each window on 0..1 features, weighted by the profile.
4. Pick the best non-overlapping windows. Each pick carries a rationale, evidence word ranges and hook options.
"""
import re
from collections import Counter
from dataclasses import dataclass

from app.schemas.media import CampaignHints, TranscriptDoc, Word
from app.schemas.moments import CandidateMoment, DiscoveryResult, EvidenceRef, HookIdea
from engines.intelligence.hook_writer import write_hooks

_TERMINAL = re.compile(r"[.?!…]['\")\]]*$")
_NUM = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|million|billion|"
                  r"percent|half|twice)\b", re.I)
_TOKEN = re.compile(r"[a-zA-Z']+")
STOP = set("""a an the and or but so to of in on at for with from by is are was were be been being am i you he she
it we they me him her us them my your his its our their this that these those there here what which who whom whose
when where why how not no yes do does did done have has had just like really very can could would should will
shall may might must if then than about into over out up down off again also too only own same some such more most
other any each both few all nor now get got going gonna wanna kind thing things know mean yeah okay oh um uh""".split())


@dataclass
class Sentence:
    i0: int  # first word index
    i1: int  # exclusive
    start: float
    end: float
    text: str
    avg_p: float
    question: bool
    terminal: bool
    clean_start: bool = True  # a real sentence start, not a pause in the middle of a phrase


# Bump when the scoring code changes: it is part of the config snapshot, so cached results are recomputed.
FINDER_VERSION = 4  # 4: written curiosity hooks (3: no sign-off lines in windows; complete-line titles)


def split_sentences(words: list[Word], gap_s: float) -> list[Sentence]:
    out: list[Sentence] = []
    i0 = 0
    for i, w in enumerate(words):
        last = i == len(words) - 1
        gap = (words[i + 1].s - w.e) if not last else 0.0
        if last or _TERMINAL.search(w.w.strip()) or gap >= gap_s:
            seg = words[i0:i + 1]
            text = "".join(x.w for x in seg).strip()
            # A pause split mid-phrase ("Let | me ask you") starts lowercase after an unterminated chunk.
            clean = not out or out[-1].terminal or text[:1].isupper() or text[:1].isdigit()
            out.append(Sentence(i0=i0, i1=i + 1, start=seg[0].s, end=seg[-1].e, text=text,
                                avg_p=sum(x.p for x in seg) / len(seg), question=text.endswith("?"),
                                terminal=bool(_TERMINAL.search(text)), clean_start=clean))
            i0 = i + 1
    return out


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text)]


def _first_token(text: str) -> str:
    t = _tokens(text)
    return t[0] if t else ""


def _strong_count(text: str, strong: set[str]) -> int:
    return sum(1 for t in _tokens(text) if t in strong)


def _hook_feature(s: Sentence, prof: dict) -> float:
    toks = _tokens(s.text)
    if not toks:
        return 0.0
    f = 0.0
    if s.question:
        f += 0.35
    if _NUM.search(s.text):
        f += 0.2
    if _strong_count(s.text, set(prof["strong_words"])):
        f += 0.25
    if "you" in toks or "your" in toks:
        f += 0.1
    if len(toks) <= 14:
        f += 0.15
    if toks[0] in prof["weak_openers"]:
        f -= 0.35
    if toks[0] in prof["context_openers"]:
        f -= 0.15
    return max(0.0, min(1.0, f))


def _payoff_feature(s: Sentence, prof: dict) -> float:
    f = 0.3 if s.terminal else 0.0
    if s.text.endswith("!"):
        f += 0.2
    f += min(0.3, 0.15 * _strong_count(s.text, set(prof["strong_words"])))
    if _NUM.search(s.text):
        f += 0.1
    if s.question:
        f -= 0.3  # ending on an unanswered question
    return max(0.0, min(1.0, f + 0.1))


def _topic(text: str) -> str | None:
    c = Counter(t for t in _tokens(text) if len(t) > 3 and t not in STOP)
    top = [w for w, _ in c.most_common(3)]
    return ", ".join(top) if top else None


def _structure(sents: list[Sentence]) -> str:
    qs = [i for i, s in enumerate(sents) if s.question]
    if qs and qs[0] < len(sents) - 1:
        return "question-answer"
    if sum(1 for s in sents if _NUM.search(s.text)) >= 2:
        return "list-or-numbers"
    if len(sents) >= 5:
        return "story"
    return "statement"


def _trim_hook(text: str, max_words: int = 12) -> str:
    words = text.split()
    t = " ".join(words[:max_words])
    return t + ("…" if len(words) > max_words else "")


# Sign-offs and channel plugs make poor on-screen hooks.
_CTA = re.compile(r"\b(subscribe|enjoyed this video|like and subscribe|link in (the )?(bio|description)|"
                  r"comment below|see you (guys )?(in the )?next|thanks for watching|smash that)\b", re.I)
# Sponsored campaigns: no swearing in on-screen text (the spoken audio is untouched).
SWEARS = re.compile(r"\b(fuck\w*|shit\w*|bitch\w*|damn|ass|asshole|bastard|dick|piss\w*)\b", re.I)


def _title_lines(s: Sentence) -> list[str]:
    """Complete lines a creator would pin as a title: the sentence, or its closing clause ("..., you need to act
    on it immediately.") when the whole sentence is too long."""
    out = [s.text] if 4 <= len(s.text.split()) <= 15 else []
    tail = s.text.rsplit(", ", 1)[-1] if s.terminal and ", " in s.text else ""
    if 4 <= len(tail.split()) <= 12 and tail != s.text:
        out.append(tail[0].upper() + tail[1:])
    return [x for x in out if not SWEARS.search(x)]


def _hooks(sents: list[Sentence], prof: dict) -> list[HookIdea]:
    sents = [s for s in sents if not _CTA.search(s.text)] or sents
    ideas: list[HookIdea] = [HookIdea(text=_trim_hook(sents[0].text), hook_type="quote",
                                      score=round(_hook_feature(sents[0], prof), 3))]
    # A short complete sentence reads like a creator's title ("Money comes second"); no cut-off "…".
    whole = [(line, s) for s in sents for line in _title_lines(s)]
    if whole:
        line, s = max(whole, key=lambda ls: _hook_feature(ls[1], prof))
        if all(h.text != line for h in ideas):
            ideas.append(HookIdea(text=line, hook_type="strong_line", score=round(_hook_feature(s, prof) + 0.1, 3)))
    q = next((s for s in sents if s.question), None)
    if q is not None and q is not sents[0]:
        ideas.append(HookIdea(text=_trim_hook(q.text), hook_type="question", score=round(_hook_feature(q, prof), 3)))
    n = next((s for s in sents if _NUM.search(s.text)), None)
    if n is not None and all(h.text != _trim_hook(n.text) for h in ideas):
        ideas.append(HookIdea(text=_trim_hook(n.text), hook_type="number", score=round(_hook_feature(n, prof), 3)))
    strong = max(sents, key=lambda s: _strong_count(s.text, set(prof["strong_words"])))
    if _strong_count(strong.text, set(prof["strong_words"])) and all(h.text != _trim_hook(strong.text) for h in ideas):
        ideas.append(HookIdea(text=_trim_hook(strong.text), hook_type="strong_line",
                              score=round(_hook_feature(strong, prof), 3)))
    ideas = ideas[:4]
    # Written curiosity hooks add context the audio doesn't (research: text that repeats the audio hooks less).
    for w in write_hooks([s.text for s in sents], prof.get("niche"))[:2]:
        if all(h.text != w.text for h in ideas) and not SWEARS.search(w.text):
            ideas.append(HookIdea(text=w.text, hook_type="curiosity", score=w.score))
    return ideas


def _score_window(sents: list[Sentence], words: list[Word], tgt: dict, prof: dict,
                  campaign_terms: list[str]) -> tuple[dict, float]:
    first, last = sents[0], sents[-1]
    dur = last.end - first.start
    n_words = last.i1 - first.i0
    gaps = [sents[k + 1].start - sents[k].end for k in range(len(sents) - 1)]
    dead = sum(g for g in gaps if g > prof["dead_air_s"])
    text = " ".join(s.text for s in sents)
    toks = _tokens(text)
    feats = {
        "hook": _hook_feature(first, prof),
        "completeness": (0.5 if last.terminal else 0.0)
                        + (0.5 if _first_token(first.text) not in prof["weak_openers"] else 0.0),
        "payoff": _payoff_feature(last, prof),
        "qa_pair": 1.0 if any(s.question for s in sents[:-1]) else 0.0,
        # 2.2-3.6 words/s reads as engaged speech; sparse speech (music, B-roll) scores low.
        "density": max(0.0, min(1.0, (n_words / max(dur, 0.1) - 1.0) / 1.6)),
        "specificity": min(1.0, 0.34 * sum(1 for s in sents if _NUM.search(s.text))),
        "no_dead_air": max(0.0, 1.0 - dead / max(dur, 0.1) * 4),
        "duration_fit": max(0.0, 1.0 - abs(dur - tgt["ideal_s"]) / max(tgt["ideal_s"], 1)),
        "campaign": 1.0 if campaign_terms and any(t in text.lower() for t in campaign_terms) else 0.0,
    }
    w = prof["weights"]
    total = 100 * sum(feats[k] * w[k] for k in w) / sum(w.values())
    return {k: round(v, 3) for k, v in feats.items()}, round(total, 1)


_LABELS = {
    "hook": ("strong opening line", "weak opening line"),
    "completeness": ("starts and ends on whole sentences", "starts mid-thought or ends without closure"),
    "payoff": ("ends on a strong line", "weak ending"),
    "qa_pair": ("contains a question and its answer", None),
    "density": ("dense, energetic speech", "sparse speech"),
    "specificity": ("concrete numbers or specifics", None),
    "no_dead_air": ("no dead air", "contains long pauses"),
    "duration_fit": ("close to the target length", "far from the target length"),
    "campaign": ("mentions a campaign term", None),
}


def _explain(feats: dict, prof: dict, first: Sentence, asr_conf: float, low_frac: float):
    strengths, weaknesses = [], []
    for k, (good, bad) in _LABELS.items():
        if feats.get(k, 0) >= 0.6 and good:
            strengths.append(good)
        elif feats.get(k, 0) <= 0.25 and bad:
            weaknesses.append(bad)
    if _first_token(first.text) in prof["context_openers"]:
        weaknesses.append("opens with a reference word; may need earlier context")
    if low_frac > 0.05:
        weaknesses.append(f"{low_frac:.0%} of words have low transcript confidence: review captions")
    top = sorted((k for k in prof["weights"]), key=lambda k: -feats[k] * prof["weights"][k])[:3]
    rationale = ("Ranked on " + ", ".join(f"{k.replace('_', ' ')} {feats[k]:.2f}" for k in top)
                 + f". ASR confidence {asr_conf:.2f}.")
    return rationale, strengths, weaknesses


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> float:
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    return inter / max(1e-6, min(a[1] - a[0], b[1] - b[0]))


def discover(doc: TranscriptDoc, prof: dict, campaign: CampaignHints | None = None,
             media_duration_s: float | None = None) -> DiscoveryResult:
    words = doc.words
    notes: list[str] = []
    if len(words) < prof["min_words_total"]:
        notes.append(f"not enough speech evidence: {len(words)} words transcribed "
                     f"(minimum {prof['min_words_total']}); candidates, if any, are low confidence")
    if not words:
        return DiscoveryResult(candidates=[], notes=notes)
    sents = split_sentences(words, prof["sentence_gap_s"])
    terms = [t.lower() for t in ([campaign.sponsor] if campaign and campaign.sponsor else [])
             + (campaign.keywords if campaign else []) if t]
    end_limit = media_duration_s or (words[-1].e + prof["end_pad_s"])

    # Only start windows on real sentence starts. Unpunctuated, all-lowercase transcripts (casual gaming chatter)
    # have almost no detectable starts, so the rule is skipped for them rather than leaving nothing to pick.
    require_clean = sum(s.clean_start for s in sents) / len(sents) >= 0.3
    pool: list[tuple[float, str, int, int, dict]] = []
    for tname, tgt in prof["targets"].items():
        for i in range(len(sents)):
            if require_clean and not sents[i].clean_start:
                continue
            for j in range(i, len(sents)):
                dur = sents[j].end - sents[i].start
                if dur > tgt["max_s"] or _CTA.search(sents[j].text):  # never run into a sign-off or plug
                    break
                if dur < tgt["min_s"]:
                    continue
                feats, total = _score_window(sents[i:j + 1], words, tgt, prof, terms)
                pool.append((total, tname, i, j, feats))
        if not any(p[1] == tname for p in pool):
            notes.append(f"no {tname} windows: source too short or too sparse for {tgt['min_s']}-{tgt['max_s']} s")

    # Fallback for very short or sparse sources: the whole speech span as one low-confidence candidate.
    if not pool:
        feats, total = _score_window(sents, words, {"ideal_s": sents[-1].end - sents[0].start}, prof, terms)
        pool.append((total, "punchline", 0, len(sents) - 1, feats))
        notes.append("used the whole speech span as a single candidate")

    pool.sort(key=lambda p: -p[0])
    picked: list[tuple] = []
    per_target: Counter = Counter()
    for total, tname, i, j, feats in pool:
        cap = prof["targets"].get(tname, {}).get("max_candidates", 5)
        if per_target[tname] >= cap:
            continue
        span = (sents[i].start, sents[j].end)
        if any(_overlap(span, (sents[pi].start, sents[pj].end)) > prof["max_overlap"]
               for _, ptn, pi, pj, _ in picked if ptn == tname):
            continue
        picked.append((total, tname, i, j, feats))
        per_target[tname] += 1

    sparse = len(words) < prof["min_words_total"]
    cands: list[CandidateMoment] = []
    for total, tname, i, j, feats in picked:
        ss = sents[i:j + 1]
        ws = words[ss[0].i0:ss[-1].i1]
        asr = sum(w.p for w in ws) / len(ws)
        low = sum(1 for w in ws if w.low) / len(ws)
        rationale, strengths, weaknesses = _explain(feats, prof, ss[0], asr, low)
        # Confidence is about evidence quality (ASR and amount of speech), not about how good the moment is.
        confidence = round(max(0.05, min(1.0, asr * (1 - low) * (0.4 if sparse else 1.0))), 3)
        evidence = [EvidenceRef(word_start_idx=ss[0].i0, word_end_idx=ss[0].i1, quote=ss[0].text, role="hook")]
        if len(ss) > 1:
            evidence.append(EvidenceRef(word_start_idx=ss[-1].i0, word_end_idx=ss[-1].i1, quote=ss[-1].text,
                                        role="payoff"))
        if i > 0:
            prev = sents[i - 1]
            evidence.append(EvidenceRef(word_start_idx=prev.i0, word_end_idx=prev.i1, quote=prev.text,
                                        role="context"))
        cands.append(CandidateMoment(
            start_s=round(max(0.0, ss[0].start - 0.05), 3),
            end_s=round(min(end_limit, ss[-1].end + prof["end_pad_s"]), 3),
            target=tname, topic=_topic(" ".join(s.text for s in ss)), structure=_structure(ss),
            selection_rationale=rationale, feature_scores=feats, score_total=total, strengths=strengths,
            weaknesses=weaknesses, confidence=confidence, evidence=evidence, hooks=_hooks(ss, prof)))
    cands.sort(key=lambda c: -c.score_total)
    return DiscoveryResult(candidates=cands, notes=notes)

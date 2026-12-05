"""Niche detection and per-niche short-form edit presets. Local, free, explainable: keyword evidence, no model.

Presets follow docs/editing-style-research.md (TikTok, 2026-11-29) plus common US short-form conventions:
captions mid-frame (TikTok UI covers the bottom ~20%), bold word-pop for talk content, boxed sentence-case for
explainers/news, outlined short punch lines for gaming/sports, and per-niche clip lengths. Money and motivation follow the
creator-native look of top Whop campaign shorts (TJR, 2026-12-05): one sentence-case title pinned at the top,
small phrase captions, no colour pop.
shortcut: keyword counting; misreads mixed or sarcastic content. Upgrade to a local classifier once outcomes exist.
"""
import re
from collections import Counter

# id -> label, keywords (single words or phrases), edit preset, punchline/segment lengths, extra hook words
NICHES: dict[str, dict] = {
    "podcast": {
        "label": "Podcast / interview",
        "keywords": ["podcast", "episode", "guest", "interview", "conversation", "welcome to the show", "my guest",
                     "listeners", "you know what i mean", "story", "honestly", "crazy", "i remember"],
        "style": {"caption_style": "word_pop", "words_per_line": 3, "caption_y": 0.62, "uppercase": True,
                  "highlight": "#FFD84D", "hook": True},
        "lengths": {"punchline": (12, 25, 45), "segment": (45, 70, 110)},
        "hook_words": ["story", "truth", "never", "secret", "crazy"],
    },
    "motivation": {
        "label": "Motivation / self-improvement",
        "keywords": ["discipline", "mindset", "motivation", "success", "goals", "dream", "habits", "confidence",
                     "purpose", "grind", "comfort zone", "believe", "growth", "failure", "self", "fear", "life"],
        "style": {"caption_style": "clean", "words_per_line": 4, "caption_y": 0.7, "uppercase": False,
                  "highlight": "#FFFFFF", "size": 64, "hook": True, "hook_style": "title"},
        "lengths": {"punchline": (10, 22, 40), "segment": (40, 60, 90)},
        "hook_words": ["stop", "nobody", "discipline", "truth", "change"],
    },
    "business": {
        "label": "Business / money",
        "keywords": ["money", "business", "revenue", "profit", "invest", "investing", "stocks", "market", "sales",
                     "customers", "startup", "entrepreneur", "income", "million", "dollars", "brand", "marketing",
                     "wealth", "rich", "salary", "debt", "real estate", "crypto",
                     "trade", "trading", "trader", "traders", "chart", "futures", "forex", "prop firm"],
        "style": {"caption_style": "clean", "words_per_line": 4, "caption_y": 0.7, "uppercase": False,
                  "highlight": "#FFFFFF", "size": 64, "hook": True, "hook_style": "title"},
        "lengths": {"punchline": (15, 28, 50), "segment": (45, 70, 110)},
        "hook_words": ["money", "million", "mistake", "rich", "free"],
    },
    "tech": {
        "label": "Tech / AI",
        "keywords": ["ai", "artificial intelligence", "software", "app", "code", "coding", "computer", "phone",
                     "iphone", "android", "chatgpt", "model", "data", "startup", "robot", "tech", "technology",
                     "internet", "algorithm", "laptop", "gpu"],
        "style": {"caption_style": "word_pop", "words_per_line": 3, "caption_y": 0.62, "uppercase": True,
                  "highlight": "#4FC3F7", "hook": True},
        "lengths": {"punchline": (15, 28, 50), "segment": (45, 70, 110)},
        "hook_words": ["ai", "insane", "future", "nobody", "secret"],
    },
    "gaming": {
        "label": "Gaming / stream",
        "keywords": ["game", "gaming", "gameplay", "stream", "chat", "boss", "level", "kill", "killed", "respawn",
                     "loot", "ranked", "match", "minecraft", "fortnite", "valorant", "warzone", "gg", "bro",
                     "controller", "clutch", "headshot", "noob"],
        "style": {"caption_style": "outlined", "words_per_line": 2, "caption_y": 0.66, "uppercase": True,
                  "highlight": "#FF4D6D", "hook": True, "crop": "center"},
        "lengths": {"punchline": (8, 14, 25), "segment": (25, 40, 60)},
        "hook_words": ["bro", "no way", "insane", "clutch"],
    },
    "comedy": {
        "label": "Comedy / entertainment",
        "keywords": ["funny", "joke", "laugh", "laughing", "hilarious", "comedy", "bit", "roast", "prank",
                     "stupid", "dude", "bro", "wild", "lmao", "lol", "react", "reaction"],
        "style": {"caption_style": "word_pop", "words_per_line": 2, "caption_y": 0.62, "uppercase": True,
                  "highlight": "#FFD84D", "hook": True},
        "lengths": {"punchline": (8, 16, 30), "segment": (30, 45, 75)},
        "hook_words": ["wait", "no way", "bro", "wild"],
    },
    "education": {
        "label": "Education / explainer",
        "keywords": ["learn", "explain", "science", "history", "because", "reason", "fact", "facts", "study",
                     "research", "theory", "how it works", "the answer", "example", "lesson", "teacher",
                     "university", "brain", "body", "universe", "space", "earth"],
        "style": {"caption_style": "background", "words_per_line": 4, "caption_y": 0.64, "uppercase": False,
                  "highlight": "#FFD84D", "hook": True},
        "lengths": {"punchline": (20, 35, 55), "segment": (50, 75, 115)},
        "hook_words": ["why", "how", "actually", "fact", "nobody"],
    },
    "fitness": {
        "label": "Fitness / health",
        "keywords": ["workout", "gym", "protein", "muscle", "fat", "diet", "calories", "training", "lift",
                     "lifting", "cardio", "sleep", "health", "healthy", "weight", "body", "reps", "nutrition"],
        "style": {"caption_style": "word_pop", "words_per_line": 3, "caption_y": 0.62, "uppercase": True,
                  "highlight": "#FF7A45", "hook": True},
        "lengths": {"punchline": (12, 24, 45), "segment": (40, 60, 95)},
        "hook_words": ["stop", "mistake", "never", "secret"],
    },
    "sports": {
        "label": "Sports",
        "keywords": ["game", "team", "season", "coach", "player", "players", "nba", "nfl", "soccer", "football",
                     "basketball", "goal", "score", "playoffs", "championship", "league", "draft", "mvp"],
        "style": {"caption_style": "outlined", "words_per_line": 2, "caption_y": 0.64, "uppercase": True,
                  "highlight": "#FFD84D", "hook": True},
        "lengths": {"punchline": (10, 18, 35), "segment": (35, 55, 90)},
        "hook_words": ["best", "worst", "greatest", "never"],
    },
    "news": {
        "label": "News / commentary",
        "keywords": ["government", "president", "election", "policy", "law", "court", "report", "breaking",
                     "economy", "war", "country", "politics", "senate", "congress", "official", "according to"],
        "style": {"caption_style": "background", "words_per_line": 4, "caption_y": 0.64, "uppercase": False,
                  "highlight": "#FFD84D", "hook": True},
        "lengths": {"punchline": (15, 30, 50), "segment": (45, 70, 110)},
        "hook_words": ["breaking", "why", "truth", "nobody"],
    },
    "lifestyle": {
        "label": "Lifestyle / relationships",
        "keywords": ["relationship", "dating", "boyfriend", "girlfriend", "husband", "wife", "marriage", "love",
                     "friends", "family", "mom", "dad", "skincare", "makeup", "outfit", "fashion", "travel",
                     "routine", "date"],
        "style": {"caption_style": "clean", "words_per_line": 3, "caption_y": 0.62, "uppercase": False,
                  "highlight": "#FF8FB1", "hook": True},
        "lengths": {"punchline": (12, 25, 45), "segment": (45, 70, 110)},
        "hook_words": ["never", "red flag", "truth", "love"],
    },
}
FALLBACK = "podcast"  # talking content with no clear topic edits best in the podcast style
MIN_CONFIDENCE = 0.25

_TOKEN = re.compile(r"[a-z0-9']+")


def detect_niche(text: str, title: str = "", words_per_minute: float | None = None) -> dict:
    """Best niche for a transcript (+ video title). Returns id, label, confidence 0..1 and the evidence terms."""
    body = " " + " ".join(_TOKEN.findall(text.casefold())) + " "
    head = " " + " ".join(_TOKEN.findall(title.casefold())) + " "
    n_words = max(1, body.count(" ") - 1)
    scores: dict[str, float] = {}
    evidence: dict[str, Counter] = {}
    for nid, n in NICHES.items():
        hits = Counter()
        for kw in n["keywords"]:
            k = f" {kw} "
            c = body.count(k) + 3 * head.count(k)  # the title says what the video is about
            if c:
                hits[kw] = c
        evidence[nid] = hits
        # per 1,000 words, with diminishing returns per keyword so one repeated word cannot win alone
        scores[nid] = sum(min(c, 6) for c in hits.values()) * 1000 / (n_words + 300) + 2.0 * len(hits)
    if words_per_minute is not None and words_per_minute < 40:  # little speech: gameplay, trailers, montages
        scores["gaming"] = scores.get("gaming", 0) + 8
    best, second = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:2]
    confidence = 0.0 if best[1] <= 0 else round(min(1.0, (best[1] - second[1]) / best[1] + best[1] / 60), 2)
    nid = best[0] if best[1] > 0 and confidence >= MIN_CONFIDENCE else FALLBACK
    return {"niche": nid, "label": NICHES[nid]["label"], "confidence": confidence if nid == best[0] else 0.0,
            "evidence": [k for k, _ in evidence[nid].most_common(5)],
            "scores": {k: round(v, 1) for k, v in sorted(scores.items(), key=lambda kv: -kv[1])[:4]}}


def niche_profile(prof: dict, niche: str | None) -> dict:
    """The scoring profile with this niche's clip lengths and hook words (a copy; the YAML stays the base)."""
    n = NICHES.get(niche or "")
    if not n:
        return prof
    out = {**prof, "targets": {k: dict(v) for k, v in prof["targets"].items()},
           "strong_words": sorted(set(prof["strong_words"]) | {w for w in n["hook_words"] if " " not in w}),
           "niche": niche}
    for name, (lo, ideal, hi) in n["lengths"].items():
        if name in out["targets"]:
            out["targets"][name].update(min_s=lo, ideal_s=ideal, max_s=hi)
    return out


def niche_style(niche: str | None) -> dict | None:
    n = NICHES.get(niche or "")
    return dict(n["style"]) if n else None

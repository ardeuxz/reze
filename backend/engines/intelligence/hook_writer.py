"""On-screen text hooks that add curiosity to a clip, written from the clip itself. Local, free, no model.

Patterns from docs/viral-hooks-research.md (2026-12-05): contrarian claim, mistake warning, list tease, curiosity gap
("nobody tells you"), regret ("I wish I knew"), story tease, and the speaker's own short question. The text should add
context, not repeat the audio, stay under ~8 words and show in the first 1-2 s.

Grounded by rule: a pattern fires only when the clip's own words carry it (a list tease needs "number six" in the
clip, a mistake hook needs "mistake"/"wrong"), so a hook never promises something the clip does not deliver.
shortcut: template wording and fixed weights; replace with learned weights once performance data exists.
"""
import re
from dataclasses import dataclass

from engines.intelligence.niche import NICHES

ORDINALS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10, "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
            "eighth": 8, "ninth": 9, "tenth": 10}
# A topic word that fits "Most people get ___ wrong" when the clip doesn't name one from the niche keywords.
TOPIC = {"podcast": "this", "motivation": "discipline", "business": "money", "tech": "AI", "gaming": "this game",
         "comedy": "this", "education": "this", "fitness": "training", "sports": "this game", "news": "this story",
         "lifestyle": "relationships"}
# Which patterns each niche leans on (clippers' common formats per niche); multiplies the base weight.
NICHE_BIAS = {
    "business": {"list": 1.15, "mistake": 1.15, "regret": 1.1, "contrarian": 1.1},
    "motivation": {"contrarian": 1.15, "truth": 1.15, "regret": 1.1},
    "podcast": {"story": 1.15, "truth": 1.1, "question": 1.1},
    "comedy": {"story": 1.2, "wait": 1.2},
    "gaming": {"wait": 1.3, "question": 0.8},
    "sports": {"wait": 1.15, "story": 1.1},
    "education": {"truth": 1.15, "question": 1.15, "list": 1.1},
    "tech": {"truth": 1.1, "list": 1.1, "contrarian": 1.1},
    "fitness": {"mistake": 1.2, "contrarian": 1.1},
    "lifestyle": {"story": 1.15, "truth": 1.1},
    "news": {"truth": 1.1, "question": 1.1},
}
BASE = {"list": 0.86, "mistake": 0.88, "regret": 0.84, "contrarian": 0.85, "truth": 0.83, "question": 0.8,
        "story": 0.72, "wait": 0.62}

_LIST = re.compile(r"\b(?:number|#)\s*(\d+|" + "|".join(ORDINALS) + r")\b", re.I)
_MISTAKE = re.compile(r"\b(mistakes?|wrong|biggest regret|don't do|never do|stop doing)\b", re.I)
_REGRET = re.compile(r"\b(wish (?:someone|somebody|i|they) (?:had )?(?:told|knew|known)|told me sooner|"
                     r"learned the hard way)\b", re.I)
_CONTRA = re.compile(r"\b(most people|everyone thinks|everybody thinks|people think|they tell you|"
                     r"the truth is|that's a myth|is a lie)\b", re.I)
_TRUTH = re.compile(r"\b(nobody (?:tells|talks)|no one (?:tells|talks)|secret|the truth|nobody knows|"
                    r"no one knows|what they don't)\b", re.I)
_STORY = re.compile(r"\b(i remember|one time|back when|when i was|this one time|true story|i'll never forget)\b", re.I)
_PAYOFF = re.compile(r"\b(and then|turns out|that's when|suddenly|no way|oh my god|insane|crazy)\b", re.I)


@dataclass
class WrittenHook:
    text: str
    pattern: str
    score: float
    evidence: str  # the clip words that justify the hook


def _topic(text: str, niche: str | None) -> str:
    """The niche keyword the clip actually says most (e.g. 'investing'), else the niche's default topic word."""
    if niche in NICHES:
        low = f" {' '.join(re.findall(r'[a-z0-9$]+', text.casefold()))} "
        counts = [(low.count(f" {k} "), k) for k in NICHES[niche]["keywords"] if " " not in k and len(k) > 3]
        counts = [c for c in counts if c[0]]
        if counts:
            return max(counts)[1]
    return TOPIC.get(niche or "", "this")


def write_hooks(sentences: list[str], niche: str | None) -> list[WrittenHook]:
    """Candidate on-screen hooks for one clip, best first. `sentences` are the clip's transcript sentences in order."""
    text = " ".join(sentences)
    topic = _topic(text, niche)
    cap = topic[:1].upper() + topic[1:]
    out: list[WrittenHook] = []

    def add(pattern: str, hook: str, evidence: str) -> None:
        score = BASE[pattern] * NICHE_BIAS.get(niche or "", {}).get(pattern, 1.0)
        out.append(WrittenHook(hook, pattern, round(score, 3), evidence))

    if m := _LIST.search(text):
        n = m.group(1).lower()
        n = ORDINALS.get(n, n)
        add("list", f"{cap} lesson #{n} most people skip" if niche == "business" else f"#{n} is the one nobody expects"
            if niche in ("gaming", "sports", "comedy") else f"{cap} lesson #{n}", m.group(0))
    if m := _REGRET.search(text):
        add("regret", f"I wish I knew this about {topic} sooner" if topic != "this" else "I wish I knew this sooner",
            m.group(0))
    if m := _MISTAKE.search(text):
        add("mistake", f"The {topic} mistake almost everyone makes" if topic != "this" else "Don't make this mistake",
            m.group(0))
    if m := _CONTRA.search(text):
        add("contrarian", f"Most people get {topic} wrong" if topic != "this" else "This changes how you see it",
            m.group(0))
    if m := _TRUTH.search(text):
        add("truth", f"Nobody tells you this about {topic}" if topic != "this" else "Nobody talks about this",
            m.group(0))
    if q := next((s for s in sentences if s.rstrip().endswith("?") and 3 <= len(s.split()) <= 9), None):
        add("question", q.strip(), q.strip())
    if m := _STORY.search(text):
        add("story", "Wait till you hear how this ends", m.group(0))
    if m := _PAYOFF.search(" ".join(sentences[len(sentences) // 2:])):  # the turn happens late in the clip
        add("wait", "Wait for it", m.group(0))
    elif niche in ("gaming", "sports", "comedy"):  # visual payoff formats: a safe tease that claims nothing
        out.append(WrittenHook("Wait for it", "wait", 0.5, ""))
    return sorted(out, key=lambda h: -h.score)


# Hype reaction lines that gaming/trailer clippers post above a kept frame ("I wasn't expecting his design to go this
# hard"). Opinions, not claims about the clip, so they need no grounding; {s} is the campaign's game/product name.
# No emoji: libass burns them as missing-glyph boxes.
HYPE = ["I wasn't expecting {s} to go this hard", "{s}'s aura is insane", "Can't stop rewatching this part of {s}",
        "This is why everyone's talking about {s}", "{s} looks absolutely brutal",
        "Whoever made {s} knew exactly what they were doing", "Wait until you see this part of {s}",
        "Can't wait to play {s}"]
HYPE_PLAIN = ["I wasn't expecting this to go this hard", "The aura in this is insane",
              "Whoever made this knew exactly what they were doing", "Wait until you see how this ends",
              "This part goes way too hard", "Can't stop rewatching this part"]


def hype_hooks(subject: str | None) -> list[str]:
    return [t.format(s=subject) for t in HYPE] if subject else list(HYPE_PLAIN)

"""Paste-in bridge (plan section 2): the owner pastes our prompt into their own chat app and pastes the JSON reply back.

The reply is treated exactly like an API response: parsed, validated by Pydantic, checked against the candidates we
sent. It can only change data (scores, rationale, hooks); it never produces commands. Personal use only (plan R6).
"""
import json
import re

from pydantic import BaseModel, Field, ValidationError, field_validator

MAX_ATTEMPTS = 3  # first try plus two retries, then a human decides (CLAUDE.md engineering rules)


class RankingItem(BaseModel):
    candidate_id: str
    score: float = Field(ge=0, le=100)
    rationale: str = Field(min_length=10, max_length=600)
    hooks: list[str] = Field(min_length=1, max_length=3)
    weaknesses: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("hooks")
    @classmethod
    def _hooks_short(cls, v):
        for h in v:
            if not h.strip() or len(h) > 120:
                raise ValueError("each hook must be 1-120 characters")
        return [h.strip() for h in v]


class RankingResponse(BaseModel):
    schema_version: int = 1
    rankings: list[RankingItem] = Field(min_length=1)


class BridgeError(ValueError):
    pass


SCHEMA_EXAMPLE = {
    "schema_version": 1,
    "rankings": [{"candidate_id": "<id from the list>", "score": 0, "rationale": "<one or two sentences>",
                  "hooks": ["<on-screen hook text, max 12 words>"], "weaknesses": ["<optional>"]}],
}


def build_prompt(items: list[dict], audience: str = "U.S. short-form viewers (TikTok, Instagram Reels, Facebook Reels)") -> str:
    """items: [{id, start_s, end_s, target, text}] -- text is the exact transcript of the window."""
    lines = [
        "You are reviewing candidate moments cut from a longer video, to pick the best short-form clips.",
        f"Audience: {audience}.",
        "Score each candidate 0-100 for how well it works as a standalone clip: a strong first line, a complete",
        "thought, a clear payoff, and no missing context. Do not invent facts or quotes. Only use the candidate ids",
        "given below. Hooks are short on-screen text taken from or faithful to what is said.",
        "",
        "Reply with ONLY one JSON object in exactly this shape (no commentary):",
        json.dumps(SCHEMA_EXAMPLE, indent=2),
        "",
        "Candidates:",
    ]
    for it in items:
        lines.append(f"--- id: {it['id']} | {it['target']} | {it['end_s'] - it['start_s']:.1f} s")
        lines.append(it["text"].strip())
    return "\n".join(lines)


def _extract_json(text: str) -> str:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        return fenced.group(1)
    a, b = text.find("{"), text.rfind("}")
    if a == -1 or b <= a:
        raise BridgeError("no JSON object found in the reply")
    return text[a:b + 1]


def parse_response(text: str, allowed_ids: set[str]) -> RankingResponse:
    try:
        data = json.loads(_extract_json(text))
    except json.JSONDecodeError as exc:
        raise BridgeError(f"reply is not valid JSON: {exc.msg} at line {exc.lineno}") from exc
    try:
        resp = RankingResponse.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise BridgeError(f"reply does not match the schema: {'.'.join(map(str, first['loc']))}: {first['msg']}") \
            from exc
    ids = [r.candidate_id for r in resp.rankings]
    unknown = sorted(set(ids) - allowed_ids)
    if unknown:
        raise BridgeError(f"reply contains candidate ids that were not sent (invented): {', '.join(unknown)}")
    if len(ids) != len(set(ids)):
        raise BridgeError("reply ranks the same candidate more than once")
    return resp

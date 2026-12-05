"""CandidateMoment: output of moment discovery, input to review and (Week 2) editing."""
from typing import Literal

from pydantic import BaseModel, Field

Target = Literal["punchline", "segment"]


class EvidenceRef(BaseModel):
    word_start_idx: int
    word_end_idx: int  # exclusive
    quote: str
    role: Literal["hook", "payoff", "context"]


class HookIdea(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    hook_type: Literal["quote", "question", "number", "strong_line", "ai", "curiosity"]
    score: float | None = None


class CandidateMoment(BaseModel):
    schema_version: int = 1
    start_s: float
    end_s: float
    target: Target
    topic: str | None
    structure: str
    selection_rationale: str
    feature_scores: dict[str, float]
    score_total: float = Field(ge=0, le=100)
    strengths: list[str]
    weaknesses: list[str]
    confidence: float = Field(ge=0, le=1)
    # Empty for visual-only candidates, which have no speech or generated hook.
    evidence: list[EvidenceRef] = Field(default_factory=list)
    hooks: list[HookIdea] = Field(default_factory=list)


class DiscoveryResult(BaseModel):
    schema_version: int = 1
    candidates: list[CandidateMoment]
    notes: list[str] = Field(default_factory=list)  # e.g. "not enough speech evidence"

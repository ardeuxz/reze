"""SQLAlchemy models for Week 1. Tables for later weeks are added with the code that uses them.

Conventions: UUIDv7 text keys, workspace_id on top-level tables, relative storage paths, UTC ISO strings
(docs/decisions/0002-conventions.md). Audited models are listed in AUDITED (docs/decisions/0003-audit-trail.md).
"""
from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.ids import utcnow, uuid7


class Base(DeclarativeBase):
    pass


def pk() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=uuid7)


def ws() -> Mapped[str]:
    return mapped_column(String(64), nullable=False, default="local", server_default="local")


def created() -> Mapped[str]:
    return mapped_column(String(32), nullable=False, default=utcnow)


# ---------- audit infrastructure ----------

class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    kind: Mapped[str] = mapped_column(String(32))
    app_commit: Mapped[str | None] = mapped_column(String(64))
    ffmpeg_version: Mapped[str | None] = mapped_column(String(200))
    whisper_model: Mapped[str | None] = mapped_column(String(64))
    ai_provider: Mapped[str | None] = mapped_column(String(64))
    ai_model: Mapped[str | None] = mapped_column(String(128))
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[str] = created()


class ConfigSnapshot(Base):
    __tablename__ = "config_snapshots"
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    content: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = created()


class DecisionEvent(Base):
    __tablename__ = "decision_events"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    run_id: Mapped[str | None] = mapped_column(String(36))
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str] = mapped_column(String(36))
    event_type: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(16))  # ai | heuristic | human | system
    actor_detail: Mapped[str | None] = mapped_column(String(200))
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = created()
    __table_args__ = (Index("ix_events_entity", "entity_type", "entity_id"),)


# ---------- projects and sources ----------

class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    name: Mapped[str] = mapped_column(String(200))
    platform_target: Mapped[str] = mapped_column(String(32), default="tiktok")
    status: Mapped[str] = mapped_column(String(32), default="active")
    campaign_rules: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = created()


class SourceVideo(Base):
    __tablename__ = "source_videos"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    original_path: Mapped[str] = mapped_column(Text)  # read-only, absolute (exception noted in decision 0002)
    sha256: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    duration_s: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    fps: Mapped[float | None] = mapped_column(Float)
    has_audio: Mapped[bool | None] = mapped_column(Boolean)
    probe: Mapped[dict | None] = mapped_column(JSON)
    proxy_path: Mapped[str | None] = mapped_column(Text)  # relative to storage root
    audio_path: Mapped[str | None] = mapped_column(Text)  # 16 kHz mono wav, relative
    language_mode: Mapped[str] = mapped_column(String(32), default="auto")
    hotwords: Mapped[str | None] = mapped_column(Text)
    suggested_category: Mapped[str | None] = mapped_column(String(32))
    confirmed_category: Mapped[str | None] = mapped_column(String(32))
    rights_note: Mapped[str | None] = mapped_column(Text)
    is_test_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="registered")
    created_at: Mapped[str] = created()
    __table_args__ = (UniqueConstraint("project_id", "sha256", name="uq_source_project_hash"),)


# ---------- transcripts ----------

class Transcript(Base):
    __tablename__ = "transcripts"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    source_id: Mapped[str] = mapped_column(ForeignKey("source_videos.id"))
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id"))
    model: Mapped[str] = mapped_column(String(64))
    compute_type: Mapped[str] = mapped_column(String(32))
    language_mode: Mapped[str] = mapped_column(String(32))
    detected_language: Mapped[str | None] = mapped_column(String(16))
    detected_language_prob: Mapped[float | None] = mapped_column(Float)
    initial_prompt_hash: Mapped[str | None] = mapped_column(String(64))
    hotwords: Mapped[str | None] = mapped_column(Text)
    words_path: Mapped[str] = mapped_column(Text)
    segment_count: Mapped[int] = mapped_column(Integer, default=0)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    avg_word_prob: Mapped[float | None] = mapped_column(Float)
    low_prob_count: Mapped[int] = mapped_column(Integer, default=0)
    review_status: Mapped[str] = mapped_column(String(32), default="unreviewed")
    config_snapshot_id: Mapped[str | None] = mapped_column(ForeignKey("config_snapshots.sha256"))
    input_hash: Mapped[str] = mapped_column(String(64))  # cache key: source hash + transcription config
    created_at: Mapped[str] = created()


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"
    id: Mapped[str] = pk()
    transcript_id: Mapped[str] = mapped_column(ForeignKey("transcripts.id"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    start_s: Mapped[float] = mapped_column(Float)
    end_s: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    word_start_idx: Mapped[int] = mapped_column(Integer)
    word_end_idx: Mapped[int] = mapped_column(Integer)  # exclusive
    avg_prob: Mapped[float | None] = mapped_column(Float)


# ---------- candidates ----------

class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("source_videos.id"), index=True)
    transcript_id: Mapped[str] = mapped_column(ForeignKey("transcripts.id"))
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id"))
    start_s: Mapped[float] = mapped_column(Float)  # machine values, never edited
    end_s: Mapped[float] = mapped_column(Float)
    adjusted_start_s: Mapped[float | None] = mapped_column(Float)  # human edits
    adjusted_end_s: Mapped[float | None] = mapped_column(Float)
    target: Mapped[str] = mapped_column(String(16))  # punchline | segment
    topic: Mapped[str | None] = mapped_column(Text)
    structure: Mapped[str | None] = mapped_column(String(64))
    selection_rationale: Mapped[str] = mapped_column(Text)
    feature_scores: Mapped[dict] = mapped_column(JSON, default=dict)
    score_total: Mapped[float] = mapped_column(Float)
    strengths: Mapped[list] = mapped_column(JSON, default=list)
    weaknesses: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float)
    rank: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="proposed")  # proposed|accepted|modified|rejected
    chosen_hook_id: Mapped[str | None] = mapped_column(String(36))
    scored_by: Mapped[str] = mapped_column(String(16), default="heuristic")  # heuristic | ai
    config_snapshot_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[str] = created()
    updated_at: Mapped[str] = created()


class CandidateEvidence(Base):
    __tablename__ = "candidate_evidence"
    id: Mapped[str] = pk()
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"), index=True)
    transcript_id: Mapped[str] = mapped_column(ForeignKey("transcripts.id"))
    word_start_idx: Mapped[int] = mapped_column(Integer)
    word_end_idx: Mapped[int] = mapped_column(Integer)
    quote: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(16))  # hook | payoff | context


class HookOption(Base):
    __tablename__ = "hook_options"
    id: Mapped[str] = pk()
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    hook_type: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(16))  # heuristic | ai | human
    score: Mapped[float | None] = mapped_column(Float)
    chosen: Mapped[bool] = mapped_column(Boolean, default=False)
    chosen_by: Mapped[str | None] = mapped_column(String(16))


# ---------- AI calls (paste-in bridge and providers) ----------

class AiCall(Base):
    __tablename__ = "ai_calls"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128))
    purpose: Mapped[str] = mapped_column(String(64))
    project_id: Mapped[str | None] = mapped_column(String(36))
    source_id: Mapped[str | None] = mapped_column(String(36))
    prompt_hash: Mapped[str] = mapped_column(String(64))
    prompt_path: Mapped[str] = mapped_column(Text)
    response_path: Mapped[str | None] = mapped_column(Text)
    candidate_ids: Mapped[list] = mapped_column(JSON, default=list)
    valid_json: Mapped[bool | None] = mapped_column(Boolean)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="awaiting_response")  # applied | needs_human
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = created()


# ---------- evaluation (blind protocol, R5) ----------

class EvaluationSession(Base):
    __tablename__ = "evaluation_sessions"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    name: Mapped[str] = mapped_column(String(200))
    source_ids: Mapped[list] = mapped_column(JSON, default=list)
    protocol_version: Mapped[str] = mapped_column(String(16), default="1")
    picks_locked_at: Mapped[str | None] = mapped_column(String(32))  # AI results visible only after this
    created_at: Mapped[str] = created()


class HumanReferenceMoment(Base):
    __tablename__ = "human_reference_moments"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = mapped_column(ForeignKey("evaluation_sessions.id"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("source_videos.id"))
    start_s: Mapped[float] = mapped_column(Float)
    end_s: Mapped[float] = mapped_column(Float)
    label: Mapped[str | None] = mapped_column(Text)
    entered_before_ai_results: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[str] = created()


# ---------- jobs ----------

class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    type: Mapped[str] = mapped_column(String(32))  # analyze | discover
    target_id: Mapped[str] = mapped_column(String(36))
    # queued | running | waiting (next step needs more free RAM) | done | failed | cancelled
    status: Mapped[str] = mapped_column(String(16), default="queued")
    priority: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # higher runs first
    waiting_reason: Mapped[str | None] = mapped_column(Text)
    step: Mapped[str | None] = mapped_column(String(32))
    completed_steps: Mapped[list] = mapped_column(JSON, default=list)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    resource: Mapped[str] = mapped_column(String(16), default="cpu")
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON)
    peak_ram_mb: Mapped[float | None] = mapped_column(Float)
    peak_vram_mb: Mapped[float | None] = mapped_column(Float)
    step_seconds: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = created()
    started_at: Mapped[str | None] = mapped_column(String(32))
    finished_at: Mapped[str | None] = mapped_column(String(32))


# ---------- clips (Week 2) ----------

class Clip(Base):
    __tablename__ = "clips"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("source_videos.id"))
    current_revision_id: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | approved
    created_at: Mapped[str] = created()
    updated_at: Mapped[str] = created()


class ClipRevision(Base):
    """Immutable: a DB trigger rejects UPDATE and DELETE (docs/decisions/0003-audit-trail.md)."""
    __tablename__ = "clip_revisions"
    id: Mapped[str] = pk()
    clip_id: Mapped[str] = mapped_column(ForeignKey("clips.id"), index=True)
    revision_no: Mapped[int] = mapped_column(Integer)
    parent_revision_id: Mapped[str | None] = mapped_column(String(36))
    edit_decisions: Mapped[dict] = mapped_column(JSON)  # app.schemas.clips.EditDecisionList
    hook_text: Mapped[str | None] = mapped_column(Text)
    hook_source: Mapped[str | None] = mapped_column(String(16))
    created_by: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = created()
    __table_args__ = (UniqueConstraint("clip_id", "revision_no", name="uq_clip_revision_no"),)


class Render(Base):
    __tablename__ = "renders"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    clip_id: Mapped[str] = mapped_column(ForeignKey("clips.id"), index=True)
    clip_revision_id: Mapped[str] = mapped_column(ForeignKey("clip_revisions.id"))
    kind: Mapped[str] = mapped_column(String(16))  # draft | final
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued | done | failed
    path: Mapped[str | None] = mapped_column(Text)  # relative to storage root
    settings_hash: Mapped[str] = mapped_column(String(64))  # same revision + settings = same output
    job_id: Mapped[str | None] = mapped_column(String(36))
    duration_s: Mapped[float | None] = mapped_column(Float)
    size_mb: Mapped[float | None] = mapped_column(Float)
    render_seconds: Mapped[float | None] = mapped_column(Float)
    checks: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = created()


class ComplianceReview(Base):
    """Append-only compliance check or human decision for one immutable clip revision."""
    __tablename__ = "compliance_reviews"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    clip_id: Mapped[str] = mapped_column(ForeignKey("clips.id"), index=True)
    clip_revision_id: Mapped[str] = mapped_column(ForeignKey("clip_revisions.id"), index=True)
    status: Mapped[str] = mapped_column(String(24))  # pending | approved | needs_changes
    findings: Mapped[list] = mapped_column(JSON, default=list)
    actor: Mapped[str] = mapped_column(String(16), default="system")
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = created()


# ---------- Whop campaign performance (owner-supplied social exports) ----------

class CampaignPerformance(Base):
    """Owner-supplied performance for a post made for a local campaign project."""
    __tablename__ = "campaign_performance"
    id: Mapped[str] = pk()
    workspace_id: Mapped[str] = ws()
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    clip_revision_id: Mapped[str | None] = mapped_column(ForeignKey("clip_revisions.id"), index=True)
    platform: Mapped[str] = mapped_column(String(32), default="tiktok")
    post_id: Mapped[str] = mapped_column(String(128))
    post_url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    published_at: Mapped[str] = mapped_column(String(32))
    topic: Mapped[str | None] = mapped_column(String(120))
    format: Mapped[str | None] = mapped_column(String(80))
    total_views_7d: Mapped[int | None] = mapped_column(Integer)
    us_views_7d: Mapped[int | None] = mapped_column(Integer)
    us_avg_view_duration_seconds: Mapped[float | None] = mapped_column(Float)
    us_avg_view_percentage: Mapped[float | None] = mapped_column(Float)
    shares: Mapped[int | None] = mapped_column(Integer)
    saves: Mapped[int | None] = mapped_column(Integer)
    comments: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(80), default="owner_export")
    created_at: Mapped[str] = created()
    __table_args__ = (UniqueConstraint("platform", "post_id", name="uq_campaign_post"),)


# Entities whose every insert and update must go through app.db.audit (enforced at flush time).
AUDITED = (Transcript, Candidate, CandidateEvidence, HookOption, HumanReferenceMoment, SourceVideo, Clip, ClipRevision)

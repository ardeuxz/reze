"""Whop-campaign research across TikTok, Instagram Reels and Facebook Reels.

Reference discovery opens a regular public web search in the user's browser; Reze does not call a search API,
collect results, or persist third-party reference data. Campaign performance comes from the owner's CSV exports.
"""
import csv
import io
from datetime import date
from statistics import median
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.core.ids import uuid7
from app.db.models import CampaignPerformance, Clip, ClipRevision, Project
from app.db.session import get_session

router = APIRouter(prefix="/api/v1/research")
PLATFORMS = ("tiktok", "instagram_reels", "facebook_reels")
@router.get("/status")
def research_status(s: Session = Depends(get_session, scope="function")):
    outcomes = s.query(CampaignPerformance).filter(CampaignPerformance.platform.in_(PLATFORMS)).count()
    return {"campaign_outcome_count": outcomes,
            "verdict_status": "not_calibrated",
            "verdict_note": "Results are not linked to enough clip decisions and outcomes for a validated audience verdict."}


class CsvImport(BaseModel):
    project_id: str = Field(min_length=1, max_length=36)
    platform: Literal["tiktok", "instagram_reels", "facebook_reels"]
    csv_text: str = Field(min_length=1, max_length=2_000_000)


REQUIRED_COLUMNS = {"post_id", "title", "published_at", "total_views_7d"}


def _int_required(value: str, name: str, line: int) -> int:
    try:
        number = int(value)
        if number < 0:
            raise ValueError
        return number
    except (ValueError, TypeError) as exc:
        raise ApiError(422, "invalid_csv", f"Row {line}: {name} must be a non-negative whole number.") from exc


def _int_optional(value: str, name: str, line: int) -> int | None:
    return _int_required(value, name, line) if value.strip() else None


def _float_optional(value: str, name: str, line: int) -> float | None:
    if not value.strip():
        return None
    try:
        result = float(value)
        if result < 0:
            raise ValueError
        return result
    except ValueError as exc:
        raise ApiError(422, "invalid_csv", f"Row {line}: {name} must be a non-negative number.") from exc


@router.post("/outcomes/import")
def import_outcomes(body: CsvImport, s: Session = Depends(get_session, scope="function")):
    project = s.get(Project, body.project_id)
    if project is None:
        raise ApiError(404, "campaign_not_found", "Select an existing Reze project for this Whop campaign.")
    try:
        reader = csv.DictReader(io.StringIO(body.csv_text.lstrip("\ufeff")))
        headers = {h.strip() for h in (reader.fieldnames or []) if h}
        if not REQUIRED_COLUMNS.issubset(headers):
            raise ApiError(422, "invalid_csv", "CSV needs headers: post_id,title,published_at,total_views_7d. Optional: post_url,clip_revision_id,format,us_views_7d,us_avg_view_duration_seconds,us_avg_view_percentage,shares,saves,comments.")
        rows = list(reader)
    except csv.Error as exc:
        raise ApiError(422, "invalid_csv", "Could not parse this CSV file.") from exc
    if not rows or len(rows) > 5000:
        raise ApiError(422, "invalid_csv", "Import between 1 and 5,000 post rows at a time.")

    parsed = []
    seen: set[str] = set()
    for line, raw in enumerate(rows, start=2):
        row = {str(key).strip(): (value or "").strip() for key, value in raw.items() if key}
        post_id = row.get("post_id", "")
        if not post_id or len(post_id) > 128 or post_id in seen:
            raise ApiError(422, "invalid_csv", f"Row {line}: post_id is required, unique in this file, and at most 128 characters.")
        seen.add(post_id)
        published = row.get("published_at", "")
        try:
            date.fromisoformat(published[:10])
        except ValueError as exc:
            raise ApiError(422, "invalid_csv", f"Row {line}: published_at must start with YYYY-MM-DD.") from exc
        title = row.get("title", "")
        if not title:
            raise ApiError(422, "invalid_csv", f"Row {line}: title is required.")
        total_views = _int_required(row.get("total_views_7d", ""), "total_views_7d", line)
        us_views = _int_optional(row.get("us_views_7d", ""), "us_views_7d", line)
        if us_views is not None and us_views > total_views:
            raise ApiError(422, "invalid_csv", f"Row {line}: us_views_7d cannot exceed total_views_7d.")
        revision_id = row.get("clip_revision_id", "") or None
        if revision_id:
            revision = s.get(ClipRevision, revision_id)
            clip = s.get(Clip, revision.clip_id) if revision else None
            if clip is None or clip.project_id != project.id:
                raise ApiError(422, "invalid_csv", f"Row {line}: clip_revision_id must belong to this campaign project.")
        parsed.append({"project_id": project.id, "clip_revision_id": revision_id, "platform": body.platform,
                       "post_id": post_id, "post_url": row.get("post_url", "")[:2048] or None,
                       "title": title[:1000], "published_at": published[:32], "topic": None,
                       "format": row.get("format", "")[:80] or None, "total_views_7d": total_views,
                       "us_views_7d": us_views,
                       "us_avg_view_duration_seconds": _float_optional(row.get("us_avg_view_duration_seconds", ""), "us_avg_view_duration_seconds", line),
                       "us_avg_view_percentage": _float_optional(row.get("us_avg_view_percentage", ""), "us_avg_view_percentage", line),
                       "shares": _int_optional(row.get("shares", ""), "shares", line),
                       "saves": _int_optional(row.get("saves", ""), "saves", line),
                       "comments": _int_optional(row.get("comments", ""), "comments", line)})

    changed = 0
    for values in parsed:
        row = s.query(CampaignPerformance).filter_by(platform=body.platform, post_id=values["post_id"]).one_or_none()
        if row is not None and row.project_id not in (None, project.id):
            raise ApiError(409, "post_campaign_conflict", f"Post {values['post_id']} is already attached to a different campaign.")
        if row is None:
            s.add(CampaignPerformance(id=uuid7(), source="owner_export", **values))
        else:
            for key, value in values.items():
                setattr(row, key, value)
            row.source = "owner_export"
        changed += 1
    s.flush()
    total = s.query(CampaignPerformance).filter(CampaignPerformance.platform.in_(PLATFORMS)).count()
    return {"imported": changed, "total": total}


@router.get("/outcomes/summary")
def outcomes_summary(s: Session = Depends(get_session, scope="function")):
    rows = (s.query(CampaignPerformance).filter(CampaignPerformance.platform.in_(PLATFORMS),
                                                CampaignPerformance.project_id.is_not(None)).all())
    grouped: dict[tuple[str, str], list[CampaignPerformance]] = {}
    for row in rows:
        grouped.setdefault((row.project_id, row.platform), []).append(row)
    projects = {p.id: p.name for p in s.query(Project).filter(Project.id.in_({key[0] for key in grouped}))} if grouped else {}
    return {"count": len(rows), "campaigns": [{
        "project_id": project_id, "campaign": projects.get(project_id, "Campaign"), "platform": platform,
        "count": len(items), "us_sample_count": sum(item.us_views_7d is not None for item in items),
        "median_total_views_7d": median([item.total_views_7d for item in items if item.total_views_7d is not None]) if any(item.total_views_7d is not None for item in items) else None,
        "median_us_views_7d": median([item.us_views_7d for item in items if item.us_views_7d is not None]) if any(item.us_views_7d is not None for item in items) else None,
        "linked_revisions": sum(item.clip_revision_id is not None for item in items),
    } for (project_id, platform), items in sorted(grouped.items())],
        "note": "Descriptive results from your own campaign exports. Public web search does not provide verified U.S. audience performance."}

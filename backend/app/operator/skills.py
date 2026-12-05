"""Versioned skill registry. Skills point only at tools already implemented by the backend."""
from pathlib import Path

SKILL_PROMPT = Path(__file__).parent / "skills" / "short-form-editor" / "skill.md"

VIDEO_CLIPPING = {
    "id": "video_clipping",
    "name": "Video clipping",
    "version": "1",
    "description": "Analyze local footage, discover candidate moments, review, edit and render clips.",
    "tools": ["analyze_source", "discover_candidates", "create_clip", "edit_revision", "render_clip", "export_package"],
    "permissions": {"source_files": "read-only", "local_outputs": "write", "publishing": "not available"},
    "approval_gates": ["candidate approval before final render", "human campaign review before final render when rules exist"],
    "resource_policy": "Existing resumable job queue; one heavy GPU/RAM job at a time; no external API required.",
}

SHORT_FORM_EDITOR = {
    "id": "short_form_editor",
    "name": "Short-form editor",
    "version": "1",
    "description": "Prepare clip revisions, drafts, and quality checks for the existing Whop clipping workflow.",
    "tools": ["prepare_drafts", "create_clip", "get_clip", "add_revision", "check_compliance",
              "approve_and_render", "export_package"],
    "permissions": {"source_files": "read-only", "clip_revisions": "append-only", "local_outputs": "write",
                     "platform_accounts": "no access", "publishing": "not available"},
    "approval_gates": ["owner reviews the rendered draft and acknowledges flagged/manual checks",
                        "one explicit owner action accepts the candidate and queues final render",
                        "owner exports the completed final render; publishing is unavailable"],
    "resource_policy": "Uses existing local render queue and saved preferences; no paid API provider or external service required.",
}


def list_skills() -> list[dict]:
    editor = SHORT_FORM_EDITOR.copy()
    editor["prompt"] = SKILL_PROMPT.read_text(encoding="utf-8")
    return [VIDEO_CLIPPING.copy(), editor]

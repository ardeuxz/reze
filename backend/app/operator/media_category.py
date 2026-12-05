"""Conservative, explainable category suggestions from local campaign metadata and filenames."""
import re

_GAME_TERMS = (
    "gaming", "gameplay", "video game", "world of warcraft", "warcraft", "blizzard", "valorant",
    "fortnite", "minecraft", "apex legends", "call of duty", "league of legends", "wow",
)
_TRAILER_TERMS = ("trailer", "trlr", "gameplay", "cinematic", "launch video")


def suggest_category(filename: str, project_name: str, campaign_rules: dict) -> dict | None:
    brief = str(campaign_rules.get("brief_filename") or "")
    summary = " ".join(str(x) for x in campaign_rules.get("brief_summary", []))
    checks = " ".join(str(x) for x in campaign_rules.get("manual_checks", []))
    source = str(filename)
    context = " ".join((source, project_name, brief, summary, checks)).casefold()
    game = next((term for term in _GAME_TERMS if term in context), None)
    if not game:
        return None
    trailer = next((term for term in _TRAILER_TERMS if term in source.casefold()), None)
    reason = f"Campaign/source metadata mentions {game}."
    if trailer:
        reason += f" The source name also suggests a {trailer}."
    return {"category": "gaming", "label": "Gaming trailer" if trailer else "Gaming",
            "reason": reason, "requires_confirmation": True}

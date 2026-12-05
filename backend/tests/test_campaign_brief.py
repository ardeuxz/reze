from app.operator.campaign_brief import analyze_brief


def test_campaign_posting_requirements_are_not_treated_as_video_phrases():
    result = analyze_brief("""POST SPECS
Video must be at least 10 seconds long.
Write in English.
MUST INCLUDE
Every post MUST include both of these, in this order: #ad, then #partner.
Do not use \"Sponsored\" in place of #ad.
Post must stay live for 30 days minimum.
WHAT TO DO
Never use AI voiceover.
""")
    rules = result["rules"]
    assert rules["required_phrases"] == []
    assert rules["prohibited_phrases"] == []
    assert "Video must be at least 10 seconds long" in rules["manual_checks"]
    assert "Never use AI voiceover" in rules["manual_checks"]
    assert any("#ad" in line and "#partner" in line for line in rules["posting_requirements"])
    assert any("stay live" in line for line in rules["posting_requirements"])

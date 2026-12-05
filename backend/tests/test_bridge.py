import json

import pytest

from engines.ai.bridge import BridgeError, build_prompt, parse_response

IDS = {"c1", "c2"}
GOOD = {"schema_version": 1, "rankings": [
    {"candidate_id": "c1", "score": 82, "rationale": "Opens with a sharp question and pays it off.",
     "hooks": ["Why nobody saves money"], "weaknesses": []},
    {"candidate_id": "c2", "score": 40, "rationale": "Needs earlier context to make sense.", "hooks": ["Ten percent"]},
]}


def test_prompt_contains_ids_text_and_schema():
    p = build_prompt([{"id": "c1", "start_s": 0, "end_s": 15, "target": "punchline", "text": "hello there"}])
    assert "c1" in p and "hello there" in p and '"rankings"' in p
    assert "TikTok, Instagram Reels, Facebook Reels" in p and "YouTube" not in p and "Shorts" not in p


@pytest.mark.parametrize("wrap", [
    lambda s: s,
    lambda s: f"Here you go:\n```json\n{s}\n```\nHope this helps!",
    lambda s: f"Sure! {s} Let me know.",
])
def test_valid_reply_in_common_wrappers(wrap):
    r = parse_response(wrap(json.dumps(GOOD)), IDS)
    assert [x.candidate_id for x in r.rankings] == ["c1", "c2"]


def test_invented_candidate_is_rejected():
    bad = json.loads(json.dumps(GOOD))
    bad["rankings"][1]["candidate_id"] = "c99"
    with pytest.raises(BridgeError, match="invented"):
        parse_response(json.dumps(bad), IDS)


@pytest.mark.parametrize("mutate,msg", [
    (lambda d: d["rankings"][0].update(score=140), "score"),
    (lambda d: d["rankings"][0].update(hooks=[]), "hooks"),
    (lambda d: d["rankings"][0].update(rationale="ok"), "rationale"),
    (lambda d: d["rankings"].append(dict(d["rankings"][0])), "more than once"),
])
def test_schema_violations_are_rejected_with_readable_errors(mutate, msg):
    bad = json.loads(json.dumps(GOOD))
    mutate(bad)
    with pytest.raises(BridgeError, match=msg):
        parse_response(json.dumps(bad), IDS)


def test_non_json_reply():
    with pytest.raises(BridgeError, match="no JSON"):
        parse_response("I think clip 1 is best.", IDS)
    with pytest.raises(BridgeError, match="not valid JSON"):
        parse_response('{"rankings": [ }', IDS)

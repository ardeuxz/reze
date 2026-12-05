import json

from app.operator import chat
from app.schemas.clips import Captions, Hook
from engines.editing.captions import build_ass


def test_chat_plan_uses_local_schema_constrained_model(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def read(self, _limit):
            return json.dumps({"message": {"content": json.dumps({
                "action": "prepare_drafts", "reply": "I’ll prepare reviewable drafts.", "top_n": 2,"changes":{}})}}).encode()

    def fake_open(request, timeout):
        captured["url"] = request.full_url
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(chat, "urlopen", fake_open)
    result = chat.plan_request("Find the best moments and make two drafts", "truffle.mp4", ["Use official footage"])
    assert result.action == "prepare_drafts" and result.top_n == 2
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["payload"]["model"] == "qwen2.5:3b"
    assert captured["payload"]["format"]["additionalProperties"] is False
    assert captured["payload"]["format"]["properties"]["changes"]["additionalProperties"] is False
    assert captured["timeout"] == 90
    assert captured["payload"]["options"]["num_predict"] == 192


def test_chat_plan_always_clarifies_unsupported_external_actions(monkeypatch):
    def unexpected_open(*args, **kwargs):
        raise AssertionError("unsupported requests should not be sent to the model")

    monkeypatch.setattr(chat, "urlopen", unexpected_open)
    publish = chat.plan_request("Publish this clip to TikTok", "truffle.mp4", [])
    browse = chat.plan_request("Research viral trends on the web", "truffle.mp4", [])
    assert publish.action == browse.action == "clarify"
    assert "cannot publish" in publish.reply
    assert "does not browse" in browse.reply


def test_chat_maps_common_caption_requests_to_valid_edits(monkeypatch):
    def unexpected_open(*args, **kwargs):
        raise AssertionError("known caption presets should be mapped deterministically")

    monkeypatch.setattr(chat, "urlopen", unexpected_open)
    plan = chat.plan_request("Change captions to white text with black color on the sides", "truffle.mp4", [])
    assert plan.action == "edit_clip"
    assert plan.changes == {"captions": {"style": "outlined"}}


def test_chat_maps_explicit_hook_text_and_duration_without_model(monkeypatch):
    def unexpected_open(*args, **kwargs):
        raise AssertionError("an explicit hook text and duration should be mapped directly")

    monkeypatch.setattr(chat, "urlopen", unexpected_open)
    plan = chat.plan_request(
        "Set the hook text to This changes everything and show it for two seconds.", "truffle.mp4", []
    )
    assert plan.action == "edit_clip"
    assert plan.changes == {"hook": {"enabled": True, "text": "This changes everything", "seconds": 2.0}}


def test_chat_edits_cannot_target_arbitrary_fields():
    from pydantic import ValidationError
    try:
        chat.ChatPlan(action="edit_clip", reply="Edit", changes={"source_path": "C:/anything"})
    except ValidationError:
        pass
    else:
        raise AssertionError("the planner must only edit approved EDL fields")


def test_chat_plan_rejects_non_local_endpoint(monkeypatch):
    monkeypatch.setenv("REZE_LOCAL_LLM_URL", "https://example.com")
    try:
        chat.plan_request("prepare clips", "source.mp4", [])
    except ValueError as error:
        assert "local Ollama" in str(error)
    else:
        raise AssertionError("remote model endpoints must be rejected")


def test_caption_style_export_has_requested_background_and_outline_modes():
    hook = Hook(enabled=False)
    background = build_ass([], 0, 1, Captions(style="background"), hook, None)
    outlined = build_ass([], 0, 1, Captions(style="outlined"), hook, None)
    clean = build_ass([], 0, 1, Captions(style="clean"), hook, None)
    assert ",3,0,2,5," in background
    assert ",1,4,2,5," in outlined
    assert ",1,7,2,5," in clean

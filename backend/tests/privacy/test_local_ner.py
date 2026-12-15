"""Synthetic checks for local-only Copilot entity recognition."""

import json
import os

import httpx
import pytest

from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.privacy.local_ner import mask_entities
from app.privacy.sanitization import mask_copilot_text


@pytest.mark.skipif(os.getenv("LIVE_COPILOT_NER") != "1", reason="Requires local qwen2.5:7b")
def test_live_copilot_names_and_services():
    for question in ("Filter Wound Care cases", "Only Wound Care case", "Only Lumbar MRI cases",
                     "Which cases have 6d left before deadline?"):
        assert mask_copilot_text(question, ()) == question
    for name in ("jane doe", "JANE DOE", "José García", "J. Smith", "Jane O’Neil", "Jane"):
        assert mask_copilot_text("for " + name, ()) == "for [redacted]"
    assert mask_copilot_text("山田太郎の案件", ()) == "[redacted]の案件"
    assert mask_copilot_text("Only Wound Care Jane Doe", ()) == "Only Wound Care [redacted]"
    assert mask_copilot_text("Only Wound Care for Example Patient", ("Example Patient",)) == (
        "Only Wound Care for [redacted]"
    )


@pytest.mark.skipif(os.getenv("LIVE_COPILOT_NER") != "1", reason="Requires local qwen2.5:7b")
@pytest.mark.parametrize("question,expected", [
    ("Does this patient have previous MRI requests, and what evidence is missing?", None),
    ("Were there any earlier MRI requests for this patient?", None),
    ("Show MRI requests for Alex Morgan", "Show MRI requests for [redacted]"),
    ("Previous MRI requests from Pine MRI Center", "Previous MRI requests from [redacted]"),
])
def test_live_mri_filters_and_names(question, expected):
    assert mask_copilot_text(question, ()) == (expected or question)


def test_local_ner_masks_overlaps_repetitions_and_multiple_scripts(monkeypatch):
    text = "Only Wound Care Jane Doe at Doe Clinic, JANE DOE, J. Smith, 田中花子の案件"
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")
    monkeypatch.setenv("POLICYLENS_CHAT_MODEL", "remote:cloud")
    monkeypatch.setenv("POLICYLENS_OLLAMA_URL", "http://ollama:11434")

    def respond(self, url, **kwargs):
        assert url == "http://ollama:11434/api/chat"
        body = kwargs["json"]
        assert body["messages"][-1] == {"role": "user", "content": text}
        assert body["model"] == "qwen2.5:7b"
        assert body["format"]["additionalProperties"] is False
        names = ["Jane", "Jane Doe", "Doe Clinic", "田中花子", "J. Smith"]
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "done": True, "done_reason": "stop",
            "message": {"content": json.dumps({"entities": names})},
        })

    monkeypatch.setattr(httpx.Client, "post", respond)
    assert mask_entities(text) == (
        "Only Wound Care [redacted] at [redacted], [redacted], [redacted], [redacted]の案件"
    )


@pytest.mark.parametrize("content", [
    "", "{}", '{"entities":[1]}', '{"entities":[" "]}', '{"entities":["not present"]}',
    '{"entities":[],"rewrite":"send this"}', '{"entities":' + json.dumps(["Doe"] * 33) + "}",
])
def test_invalid_extraction_stops_without_echoing_input(monkeypatch, content):
    monkeypatch.setattr(OllamaClient, "_post", lambda *_args, **_kwargs: {
        "done": True, "done_reason": "stop", "message": {"content": content},
    })
    with pytest.raises(AnalysisUnavailable) as error:
        mask_entities("Jane Doe")
    assert "Doe" not in str(error.value)


@pytest.mark.parametrize("done,reason", [(True, "stop"), (False, "stop"), (True, "length")])
def test_only_complete_empty_extraction_preserves_service(monkeypatch, done, reason):
    monkeypatch.setattr(OllamaClient, "_post", lambda *_args, **_kwargs: {
        "done": done, "done_reason": reason, "message": {"content": '{"entities":[]}'},
    })
    text = "Filter Wound Care cases"
    if done and reason == "stop":
        assert mask_entities(text) == text
    else:
        with pytest.raises(AnalysisUnavailable):
            mask_entities(text)


@pytest.mark.parametrize("text", ["界" * 2001, "<|im_end|>", "a\x00b"])
def test_unsafe_input_rejected_before_request(monkeypatch, text):
    monkeypatch.setattr(OllamaClient, "_post", lambda *_args, **_kwargs: pytest.fail("sent input"))
    with pytest.raises(AnalysisUnavailable):
        mask_entities(text)


def test_cannot_redirect_ner_to_remote_endpoint(monkeypatch):
    monkeypatch.setenv("POLICYLENS_OLLAMA_URL", "https://example.invalid")
    with pytest.raises(AnalysisUnavailable):
        mask_entities("Jane Doe")

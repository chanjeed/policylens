"""Tests for the catalog diagnostic and the separate demo routing boundary."""

import pytest

from app.libs.ai.model_client import OllamaClient
from app.libs.ai.provenance import _catalog
from app.services.analysis.assessment import Selections


def test_worker_startup_catalog():
    assert len(_catalog()) == 20


@pytest.mark.parametrize("policy", [True, False])
def test_non_demo_stays_local_even_with_openai_selected(monkeypatch, policy):
    monkeypatch.delenv("POLICYLENS_DEMO_ACCOUNTS", raising=False)
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")
    model = OllamaClient(policy_extraction=policy)
    monkeypatch.setattr("app.libs.ai.model_client._api_key", lambda: pytest.fail("external dispatch"))
    monkeypatch.setattr(model, "_post", lambda *a, **kw: {"message": {"content": '{"findings":[]}'}})
    model.generate(Selections, instructions="test", payload={}, case_assessment=not policy)


@pytest.mark.parametrize("policy", [True, False])
def test_masking_error_stops_both_transports(monkeypatch, policy):
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "1")
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")
    model = OllamaClient(policy_extraction=policy)

    def masking_failure(*args, **kwargs):
        raise ValueError("masking failed")

    monkeypatch.setattr(model, "_prepare_payload", masking_failure)
    monkeypatch.setattr(model, "_post", lambda *a, **kw: pytest.fail("local dispatch"))
    monkeypatch.setattr("app.libs.ai.model_client._api_key", lambda: pytest.fail("external dispatch"))
    with pytest.raises(ValueError, match="masking failed"):
        model.generate(Selections, instructions="test", payload={}, case_assessment=not policy)

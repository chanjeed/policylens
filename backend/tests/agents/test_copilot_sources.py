"""Pin the model input and the server's handling of selected evidence."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.agents.copilot import agent
from app.libs.ai.model_client import AnalysisUnavailable
from app.services.policies.search import Passage


@pytest.fixture
def ask(monkeypatch):
    db = Mock()
    db.scalars.return_value = ["attachment"]
    case = SimpleNamespace(id="case", document_version=2)
    analysis = SimpleNamespace(result={"pages": [
        {"document_id": "attachment", "page": 3, "text": "Tried therapy. Pain persists."},
        {"document_id": "other-case", "page": 1, "text": "Out of scope."},
    ]})
    rule = Passage("R", "policy", 6, "Document therapy.")
    monkeypatch.setattr(agent, "active_analysis", lambda db, case: analysis)
    monkeypatch.setattr(agent, "_policy", lambda db, result: [rule])
    monkeypatch.setattr(agent, "redact", lambda case, text: text.replace("Pain", "Symptom"))
    monkeypatch.setattr(agent, "rank_passages", lambda queries, passages, embed, **kwargs: [passages])

    def retrieve(numbers, quote):
        model = Mock()
        model.generate.return_value = agent.Selection(relevant_sources=numbers, exact_answer=quote)
        answer = agent.retrieve(db, case, model, "Which therapy?", "Summarize the history.")
        model.generate.assert_called_once()
        assert model.generate.call_args.kwargs["payload"] == {
            "question": "Which therapy?", "previous_question": "Summarize the history.",
            "sources": [
                {"number": 1, "kind": "clinical", "text": "Tried therapy. Symptom persists."},
                {"number": 2, "kind": "policy", "text": "Document therapy."},
            ],
        }
        return answer

    return retrieve


@pytest.mark.parametrize("quote, displayed", [
    ("Tried therapy.", "Tried therapy."),
    ("Unsupported.", "Tried therapy. Symptom persists."),
])
def test_answer_order_and_clinical_citation(ask, quote, displayed):
    text, citations = ask([2, 1, 1], quote)
    assert text == f"Policy · p. 6 — Document therapy.\nClinical · p. 3 — {displayed}"
    assert citations == [{"document_id": "attachment", "page": 3, "text": "Tried therapy. Symptom persists."}]


def test_unknown_source_invalidates_entire_selection(ask):
    with pytest.raises(AnalysisUnavailable, match="Unverified source reference"):
        ask([1, 99], "")

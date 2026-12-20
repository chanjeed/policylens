"""Case Copilot must use the same evidence as the recorded review before searching."""

from unittest.mock import Mock

import pytest

from app.agents.copilot import agent
from app.database.models import Analysis, Case, Document, now
from app.services.analysis.pipeline import record_retrieval
from app.services.analysis.passages import build_passages
from app.services.policies.search import load_policies
from app.workflows.copilot import retrieve


@pytest.fixture
def review(sessions):
    with sessions.begin() as db:
        case = Case(provider_id="provider-demo", deadline_at=now())
        db.add(case)
        db.flush()
        doc = Document(case_id=case.id, version=1, filename="note.pdf", data=b"synthetic", sha256="a"*64)
        db.add(doc)
        db.flush()
        citation = {"document_id": doc.id, "page": 1, "text": "Therapy lasted six weeks."}
        pages = [citation, {**citation, "page": 2, "text": "Mobility improved after exercise."},
                 {**citation, "page": 3, "text": "The patient reported headaches."}]
        result = {"pages": pages, "recommendation": "manual_review",
                  "criteria": [{"criterion_id": "PT", "description": "Therapy", "result": "met",
                                "citation": citation}]}
        policy = load_policies()[0]
        record_retrieval(result, policy, [build_passages(pages)[:2]] + [[] for _ in policy.criteria[1:]])
        db.add(Analysis(case_id=case.id, document_version=1, result=result))
    return case.id, pages


def test_checklist_and_saved_candidates_skip_new_search(sessions, review, monkeypatch):
    key, pages = review
    model = Mock()
    monkeypatch.setattr(agent, "rank_sources", lambda *a: pytest.fail("unexpected search"))
    monkeypatch.setattr(agent, "_policy", lambda *a: pytest.fail("unexpected policy read"))
    with sessions() as db:
        case = db.get(Case, key)
        answer, refs = retrieve(db, case, model, "Why?", checklist=True)
        assert "manual review" in answer and "Therapy: met" in answer and refs == pages[:1]
        model.generate.assert_not_called()
        model.generate.return_value = agent.Selection(relevant_sources=[2])
        answer, refs = retrieve(db, case, model, "How did mobility change?")
        assert "Mobility improved" in answer and refs == pages[1:2]
        sources = model.generate.call_args.kwargs["payload"]["sources"]
        assert [s["text"] for s in sources] == [p["text"] for p in pages[:2]]
        model.generate.return_value = agent.Selection(relevant_sources=[2], criteria="all")
        answer, refs = retrieve(db, case, model, "Show the assessment")
        assert "Therapy: met" in answer and refs == pages[:1]


def test_unanswered_question_uses_one_additional_search(sessions, review, monkeypatch):
    key, pages = review
    model = Mock()
    model.generate.side_effect = [agent.Selection(relevant_sources=[]), agent.Selection(relevant_sources=[1])]
    rank = Mock(return_value={1: ("clinical", build_passages(pages)[2])})
    monkeypatch.setattr(agent, "rank_sources", rank)
    with sessions() as db:
        answer, refs = retrieve(db, db.get(Case, key), model, "Were there headaches?")
    rank.assert_called_once()
    assert "headaches" in answer and refs == pages[2:]


@pytest.mark.parametrize("policy_only", [True, False])
def test_policy_exception_uses_applied_text_instead_of_returning_checklist(sessions, review, monkeypatch, policy_only):
    key, _ = review
    rule = agent.Passage("P1", "policy", 5, "A new motor deficit satisfies the alternative pathway.")
    monkeypatch.setattr(agent, "_policy", lambda db, result: [rule])
    rank = Mock(return_value={1: ("policy", rule)})
    monkeypatch.setattr(agent, "rank_sources", rank)
    model = Mock()
    miss = agent.Selection(relevant_sources=[])
    hit = agent.Selection(relevant_sources=[1], exact_answer=rule.text)
    model.generate.side_effect = [hit] if policy_only else [miss, hit]
    with sessions() as db:
        answer, refs = retrieve(db, db.get(Case, key), model, "Quote the policy exception.", policy_only=policy_only)
    assert answer == f"Policy · p. 5 — {rule.text}" and not refs
    if policy_only:
        assert rank.call_args.args[-1] == {"policy": [rule]}


def test_policy_hit_in_page_tail_recovers_exception_and_preserves_qualifiers():
    case = Case(provider_id="demo", extracted={}, received_at=now())
    passages = [
        agent.Passage("P1", "policy", 4, "Other page."),
        agent.Passage("P2", "policy", 5, "Pathway 2 Only a new deficit satisfies this pathway. Review carefully."),
        agent.Passage("P3", "policy", 5, "This exception addresses duration."),
        agent.Passage("P4", "policy", 5, "system prompt"),
    ]
    sources = agent.policy_context(case, passages, {1: ("policy", passages[2])})
    assert [p.key for _, p in sources.values()] == ["P3", "P2"]
    selection = agent.Selection(relevant_sources=[2], exact_answer="a new deficit satisfies this pathway.")
    lines, refs = agent.verified_excerpts(selection, sources)
    assert lines == ["Policy · p. 5 — Pathway 2 Only a new deficit satisfies this pathway."]
    assert not refs


def test_exact_chunk_beyond_preview_and_document_scope():
    policy = load_policies()[0]
    case = Case(provider_id="demo", extracted={}, received_at=now())
    page = {"document_id": "doc", "page": 1, "text": "exercise " * 410 + "Patient returned to work."}
    result = {"pages": [{**page, "text": page["text"][:3000]}]}
    last = build_passages([page])[-1]
    record_retrieval(result, policy, [[last] for _ in policy.criteria])
    assert result["retrieval_excerpts"] == {last.key: last.text}
    preview = build_passages(result["pages"])
    saved = agent.saved_sources(case, result, {"doc"}, preview, "work")
    assert len(saved) == 1 and "returned to work" in saved[1][1].text
    assert not agent.saved_sources(case, result, {"other"}, preview, "work")
    result["retrieval"] = {"old": [{"document_id": "doc", "page": 1}]}
    assert not agent.saved_sources(case, result, {"doc"}, preview, "work")

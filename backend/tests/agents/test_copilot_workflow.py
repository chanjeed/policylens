"""Assignment questions against synthetic case records and a frozen queue."""

from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from time import perf_counter
from uuid import uuid4

import pytest

from app.database.models import Analysis, Audit, Case, Document
from app.libs.ai.model_client import OllamaClient
from app.routers import copilot
from app.services.analysis.passages import load_rules
from app.services.policies.search import load_policies


NOW = datetime(2026, 12, 15, 12, tzinfo=UTC)
RISK = "Which expedited requests are at risk of missing the 72-hour deadline, and why are they stuck?"
MRI = ("A fax requests a lumbar spine MRI for 3 weeks of low back pain. "
       "Which criteria are met, not met or unclear? Include the exception and missing documents.")


@pytest.fixture
def routing(monkeypatch):
    if os.getenv("POLICYLENS_LIVE_ISSUE7") == "1":
        monkeypatch.setenv("POLICYLENS_COPILOT_PROVIDER", "openai")
        monkeypatch.setenv("POLICYLENS_COPILOT_ENGINE", "agents_sdk")
        return "openai"

    def post(self, route, body, **kwargs):
        if "tools" in body:
            name = "expedited_risk" if "expedited requests" in str(body["messages"]) else "review_criteria"
            return {"message": {"tool_calls": [{"function": {"name": name, "arguments": {}}}]}}
        pytest.fail("Checklist and deadline reads must not require further inference")

    monkeypatch.setattr(OllamaClient, "_post", post)
    return "ollama"


def ask(client, path, question, sessions):
    start = perf_counter()
    response = client.post(path + "/stream", json={"question": question})
    elapsed = perf_counter() - start
    assert response.status_code == 200
    frames = response.text.strip().split("\n\n")
    assert frames[-1].startswith("event: done\n")
    result, = [frame for frame in frames if frame.startswith("event: result\n")]
    with sessions() as db:
        audit = db.query(Audit).filter_by(action="copilot", outcome="allowed").order_by(Audit.created_at.desc()).first()
        details = audit.details
        print(f"{elapsed:.3f}s tools={details.get('tools')} model_ms={details.get('elapsed_ms')} "
              f"input={details.get('prompt_eval_count')} output={details.get('eval_count')}")
        assert details["tools"] == (["review_criteria"] if question == MRI else ["expedited_risk"])
    return json.loads(result.split("data: ", 1)[1])


@pytest.mark.parametrize("observation,status", [
    ("Low back pain for three weeks. Treatment duration is unknown.", "unclear"),
    ("Three weeks of conservative care. No new or progressive motor deficit.", "not_met"),
    ("Three weeks of conservative care. A new motor deficit is documented.", "met"),
])
def test_lumbar_answer(user, sessions, routing, observation, status):
    policy = next(p for p in load_policies() if p.id == "SYN-001")
    pages = load_rules(policy, None)
    assert any(p.page == 4 and "six completed weeks" in p.text for p in pages)
    assert any(p.page == 5 and "new or progressive motor deficit" in p.text for p in pages)
    assert any(p.page == 7 and "conservative care summary" in p.text for p in pages)
    with sessions.begin() as db:
        case = Case(provider_id="provider-demo", received_at=NOW, deadline_at=NOW + timedelta(days=7),
                    service_code="SYN-SVC-001", status="needs_review")
        db.add(case)
        db.flush()
        key = case.id
        doc = Document(case_id=key, version=1, filename="synthetic.txt", data=observation.encode(),
                       sha256=hashlib.sha256(observation.encode()).hexdigest())
        db.add(doc)
        db.flush()
        page = {"document_id": doc.id, "page": 1, "text": observation}
        criteria = []
        for rule in policy.criteria[1:]:
            clinical = rule.id == "SYN-001-C2"
            criteria.append(dict(criterion_id=rule.id, criterion_text=rule.text, policy_page=rule.page,
                                 supporting_policy_pages=list(rule.supporting_pages),
                                 required_documents=list(rule.required_documents),
                                 result=status if clinical else "unclear", citation=page if clinical else None))
        db.add(Analysis(case_id=key, document_version=1, result={
            "policy": {k: getattr(policy, k) for k in ("id", "version", "plan_id", "source")},
            "criteria": criteria, "pages": [page], "recommendation": "manual_review",
        }))
    nurse = user("nurse")
    path = f"/api/cases/{key}"
    result = ask(nurse, path + "/copilot", MRI, sessions)
    assert result["mode"] == "agent"
    assert result["provider"] == routing
    answer = result["answer"]
    assert page in result["citations"]
    assert f"{policy.criteria[1].text}: {status}" in answer
    for phrase in ("SYN-001", "Policy p. 4, 5", "Policy p. 7", "source page 1",
                   observation, "Documentation to verify: conservative care summary"):
        assert phrase in answer
    detail = nurse.get(path).json()
    assert detail["ai_recommendation"] == "pend_for_review" and not detail["final_decision"]


def test_expedited_queue(user, sessions, routing, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(copilot, "datetime", Clock)
    cases = {}
    with sessions.begin() as db:
        for key, seconds, status in [
            ("late", -1, "pended_info"), ("due", 0, "ready"), ("soon", 1, "received"),
            ("edge", 86400, "awaiting_second_review"), ("outside", 86401, "ready"),
            ("done", 3600, "approved"), ("routine", 3600, "ready"),
        ]:
            deadline = NOW + timedelta(seconds=seconds)
            hours = 168 if key == "routine" else 72
            cases[key] = Case(id=str(uuid4()), provider_id="provider-demo",
                              urgency="standard" if hours == 168 else "expedited",
                              status=status, received_at=deadline - timedelta(hours=hours), deadline_at=deadline)
            db.add(cases[key])
    path = f"/api/cases/{cases['late'].id}/copilot"
    for role in ("intake", "provider", "other-provider", "systemadmin"):
        denied = user(role).post(path, json={"question": RISK})
        assert denied.status_code in {403, 404}
        assert "minutes remaining" not in denied.text
    for role in ("nurse", "physician"):
        result = ask(user(role), path, RISK, sessions)
        assert result["mode"] == "agent"
        assert result["provider"] == routing
        lines = result["answer"].splitlines()[1:]
        assert len(lines) == 4
        for line, fragments in zip(lines, [
            (cases["late"].case_number, "less than 1 minute overdue", "provider response", "Follow up"),
            (cases["due"].case_number, "due now", "reviewer decision", "Review"),
            (cases["soon"].case_number, "less than 1 minute remaining", "document processing", "Check"),
            (cases["edge"].case_number, "1440 minutes remaining", "second reviewer", "Contact"),
        ], strict=True):
            assert all(part in line for part in fragments), line

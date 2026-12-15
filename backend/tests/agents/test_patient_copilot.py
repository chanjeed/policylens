"""Case-scoped historical facts stay outside model inputs and audit metadata."""

from datetime import UTC, date, datetime
import json

import pytest
from sqlalchemy import select

from app.database.models import Audit, Case, HistoricalDecision, Patient
from app.libs.ai.model_client import OllamaClient


@pytest.fixture
def endpoint(sessions):
    with sessions.begin() as db:
        member = "SYN-MEMBER-007"
        db.add(Patient(id=member, first_name="Example", last_name="Patient",
                       birth_date=date(1982, 7, 12), gender="F"))
        case = Case(provider_id="provider-demo", member_id=member,
                    received_at=datetime(2025, 7, 11, tzinfo=UTC), deadline_at=datetime(2025, 7, 13, tzinfo=UTC))
        db.add(case)
        db.flush()
        for day, service, decision, reason in [
            (1, "Lumbar MRI", "denied", "Exam report missing."),
            (3, "Cervical MRI", "approved", "Criteria met."),
            (6, "Home Oxygen", "denied", "Oximetry missing."),
            (12, "Lumbar MRI", "denied", "Future finding."),
        ]:
            db.add(HistoricalDecision(id=f"prior-{day}", patient_id=member,
                                      service_code=f"DEMO-{day}", service_name=service, decision=decision,
                                      reason=reason, decision_date=datetime(2025, 7, day, tzinfo=UTC)))
        return f"/api/cases/{case.id}/copilot"


@pytest.mark.parametrize("tool,question,expected,excluded", [
    ("patient_age", "What is this patient's age?", "42 years old", "MRI"),
    ("patient_mri_history", "Has this patient requested an MRI before?", "2 prior MRI authorization decisions", "Oxygen"),
    ("patient_latest_decision", "What was the previous decision?", "Home Oxygen · denied", "MRI"),
    ("patient_denials", "Has this patient been denied before?", "2 prior denials", "approved"),
    ("patient_denial_reason", "Why was the previous request denied?", "Oximetry missing.", "Exam report"),
    ("patient_history", "Show previous authorization requests.", "3 prior authorization decisions", "Exam report"),
])
def test_patient_questions(user, endpoint, sessions, monkeypatch, tool, question, expected, excluded, caplog):
    caplog.set_level("INFO")
    bodies = []

    def post(self, route, body, **kwargs):
        bodies.append(json.dumps(body))
        assert tool in {entry["function"]["name"] for entry in body["tools"]}
        return {"message": {"tool_calls": [{"function": {"name": tool, "arguments": {}}}]}}

    monkeypatch.setattr(OllamaClient, "_post", post)
    nurse = user("nurse")
    result = nurse.post(endpoint, json={"question": question}).json()
    assert result["mode"] == "agent" and result["citations"] == []
    assert expected in result["answer"] and excluded not in result["answer"]
    assert "2025-07-12" not in result["answer"]
    assert nurse.get(endpoint).json()["turns"][0]["intent"] == tool
    with sessions() as db:
        details = db.scalar(select(Audit.details).where(Audit.action == "copilot"))
        assert details["tools"] == [tool]
        assert expected not in str(details) and question not in str(details)
        assert bodies
        for marker in ("SYN-MEMBER-007", "Example Patient", "1982-07-12"):
            assert marker not in str((bodies, caplog.text, details, result))


def test_other_provider_cannot_read_patient_turns(user, endpoint, sessions, monkeypatch):
    def post(self, route, body, **kwargs):
        return {"message": {"tool_calls": [{"function": {"name": "patient_history", "arguments": {}}}]}}

    monkeypatch.setattr(OllamaClient, "_post", post)
    nurse = user("nurse")
    assert nurse.post(endpoint, json={"question": "Show previous authorization requests."}).is_success
    assert nurse.get(endpoint).json()["turns"][0]["intent"] == "patient_history"
    other = user("other-provider")
    with sessions() as db:
        before = set(db.scalars(select(Audit.id).where(Audit.outcome == "denied")))
    response = other.get(endpoint)
    assert response.status_code in {403, 404}
    with sessions() as db:
        event, = [row for row in db.scalars(select(Audit).where(Audit.outcome == "denied"))
                  if row.id not in before]
        assert "patient_history" not in response.text
        for marker in ("Lumbar MRI", "SYN-MEMBER-007", "Example Patient", "1982-07-12"):
            assert marker not in response.text and marker not in str(event.details)


def test_remote_follow_up_combines_filters_without_sending_records(user, endpoint, monkeypatch):
    requests = []
    choices = iter([["patient_mri_history", "patient_denial_reason"], ["patient_age"]])

    def generate(schema, *, content, **kwargs):
        for secret in ("SYN-MEMBER-007", "Example Patient", "1982", "2025-07", "Lumbar", "Oximetry", "Exam report"):
            assert secret not in content
        requests.append(json.loads(content))
        return schema.model_validate({"tools": next(choices)})

    monkeypatch.setenv("POLICYLENS_COPILOT_PROVIDER", "openai")
    monkeypatch.setattr("app.agents.copilot.model._api_key", lambda: "test-only")
    monkeypatch.setattr("app.agents.copilot.model.openai_client.generate", generate)
    physician = user("physician")
    first = physician.post(endpoint, json={
        "question": "却下の理由は？", "previous": "Example Patient (SYN-MEMBER-007) の過去の MRI 申請は？",
    }).json()
    assert "Exam report missing." in first["answer"] and "Oximetry" not in first["answer"]
    assert "MRI" in requests[0]["previous_topic"]
    second = physician.post(endpoint, json={
        "question": "この患者は何歳ですか？", "previous": "却下の理由は？",
    }).json()
    assert "42 years old" in second["answer"] and "MRI" not in second["answer"]
    assert len(requests) == 2


def test_case_copilot_stream(user, endpoint, monkeypatch):
    monkeypatch.setenv("POLICYLENS_COPILOT_ENGINE", "agents_sdk")
    async def simulate(client, remote, context, content, descriptions):
        context.accept("patient_history", "patient_history")
    monkeypatch.setattr("app.agents.copilot.sdk.run", simulate)
    result = user("nurse").post(endpoint + "/stream", json={"question": "Prior requests?"})
    assert "event: result" in result.text
    assert result.text.index("history") < result.text.index("validating") < result.text.index("event: result")
    assert result.text.endswith("event: done\ndata: {}\n\n")


def test_history_shows_newest_five_with_total(user, endpoint, sessions, monkeypatch):
    monkeypatch.setattr(OllamaClient, "choose_tools", lambda *a, **kw: ["patient_history"])
    with sessions.begin() as db:
        for day in (7, 8, 9):
            db.add(HistoricalDecision(id=f"prior-{day}", patient_id="SYN-MEMBER-007",
                                      service_code="DEMO-PT", service_name="Physical Therapy", decision="approved",
                                      reason="Criteria met.", decision_date=datetime(2025, 7, day, tzinfo=UTC)))
    result = user("nurse").post(endpoint, json={"question": "Show previous authorization requests."}).json()
    answer = result["answer"]
    assert "6 prior authorization decisions" in answer and "Showing the latest 5" in answer
    assert answer.count("\n- ") == 5 and "Lumbar MRI" not in answer
    assert answer.index("2025-07-09") < answer.index("2025-07-03")


def test_no_match_is_distinct_from_no_prior_records(user, endpoint, sessions, monkeypatch):
    monkeypatch.setattr(OllamaClient, "choose_tools", lambda *a, **kw: ["patient_history"])
    question = {"question": "Show previous authorization requests."}
    case_id = endpoint.split("/")[3]
    nurse = user("nurse")
    with sessions.begin() as db:
        db.get(Case, case_id).received_at = datetime(2025, 6, 30, tzinfo=UTC)
    assert "No prior" in nurse.post(endpoint, json=question).json()["answer"]
    with sessions.begin() as db:
        db.get(Case, case_id).member_id = None
    assert "unavailable" in nurse.post(endpoint, json=question).json()["answer"]


@pytest.mark.parametrize("streaming", [False, True])
def test_patient_change_during_inference_discards_answer(user, endpoint, sessions, monkeypatch, streaming):
    def choose(*args, **kwargs):
        with sessions.begin() as db:
            db.get(Case, endpoint.split("/")[3]).member_id = None
        return ["patient_age"]

    monkeypatch.setattr(OllamaClient, "choose_tools", choose)
    question = {"question": "What is this patient's age?"}
    if streaming:
        response = user("nurse").post(endpoint + "/stream", json=question)
        assert "event: error" in response.text and "409" in response.text
        assert "event: result" not in response.text
        return
    assert user("provider").post(endpoint, json=question).status_code == 403
    response = user("nurse").post(endpoint, json=question)
    assert response.status_code == 409 and response.json()["detail"] == "case_changed"

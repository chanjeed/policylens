"""Case-scoped Copilot answers and access boundaries."""

import pytest

from app.database.models import Analysis, Case, Document


@pytest.fixture
def case(user):
    response = user("intake").post("/api/intakes/json", json={
        "external_id": "case-info-demo", "provider_id": "provider-demo",
        "member_id": "SYN-MEMBER-007", "service_code": "SYN-SVC-001",
    })
    assert response.status_code == 202, response.text
    return response.json()


def test_case_info_only_uses_current_analysis(user, sessions, case):
    nurse = user("nurse")
    path = f"/api/cases/{case['id']}/tools/case_info"
    with sessions.begin() as db:
        item = db.get(Case, case["id"])
        db.add(Analysis(case_id=item.id, document_version=item.document_version,
                        result={"policy": {"id": "SYN-POLICY"}}))

    response = nurse.get(path)
    assert response.status_code == 200, response.text
    assert response.json()["tool"] == "case_info"
    result = response.json()["result"]
    assert result["case_id"] == case["id"]
    assert result["status"] == case["status"]
    assert result["member_id"] == result["provider_id"] == "[redacted]"
    assert result["policy_id"] == "SYN-POLICY"
    assert result["document_count"] == 0

    with sessions.begin() as db:
        item = db.get(Case, case["id"])
        item.document_version += 1
        db.add(Document(case_id=item.id, version=item.document_version,
                        filename="note.pdf", data=b"note", sha256="a" * 64))
    updated = nurse.get(path).json()["result"]
    assert updated["document_count"] == 1
    assert updated["policy_id"] is None


@pytest.mark.parametrize("question", ["What is this case about?", "この案件の期限は？"])
def test_case_info_answer_and_history(user, case, question):
    nurse = user("nurse")
    path = f"/api/cases/{case['id']}/copilot"
    response = nurse.post(path, json={"question": question})
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert case["id"] in answer
    assert "SYN-MEMBER-007" not in answer
    assert "provider-demo" not in answer
    assert response.json()["citations"] == []
    assert nurse.get(path).json()["turns"][0]["intent"] == "case_info"


@pytest.mark.parametrize("account", ["provider", "intake"])
def test_case_info_requires_copilot_capability(user, case, account):
    client = user(account)
    path = f"/api/cases/{case['id']}"
    assert client.get(path + "/tools/case_info").status_code == 403
    assert client.post(path + "/copilot", json={"question": "What is this case about?"}).status_code == 403


def test_expedited_queue_question_keeps_risk_intent(user, case):
    nurse = user("nurse")
    path = f"/api/cases/{case['id']}/copilot"
    response = nurse.post(path, json={"question": "Which expedited cases are at risk?"})
    assert response.status_code == 200, response.text
    assert nurse.get(path).json()["turns"][0]["intent"] == "expedited_risk"

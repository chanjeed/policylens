"""Exercise PDF ingestion through publication in the isolated API test database."""

from io import BytesIO

from reportlab.pdfgen.canvas import Canvas

from app.libs.ai.model_client import AnalysisUnavailable, InferenceTimeout, OllamaClient
from app.services.policies.extraction import extract_policy, process_policy_once
from app.services.policies.lcd_candidates import cover_fields
from app.services.policies.library import published_policies


LABELS = """Policy Title: Cataract Extraction
Policy ID: SYN-002
Version: 1
Plan ID: DEMO-HEALTH
Service Code: SYN-SVC-002"""
EXPECTED = {
    "title": "Cataract Extraction", "policy_id": "SYN-002", "version": "1",
    "plan_id": "DEMO-HEALTH", "service_codes": ["SYN-SVC-002"],
}


def policy_pdf(passages, header="Policy ID: TEST-REFERRAL"):
    buffer = BytesIO()
    pdf = Canvas(buffer)
    for i, line in enumerate(header.splitlines()):
        pdf.drawString(50, 700 - 20 * i, line)
    pdf.showPage()
    for text in passages:
        pdf.drawString(50, 700, text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_synthetic_cover_beats_blank_or_incorrect_model_metadata():
    rule = "The clinician must document functional impairment."

    class Model:
        def generate(self, schema, **kwargs):
            return schema(policy_id="WRONG", service_codes=["WRONG"], criteria=[
                {"text": rule, "page": 1, "required_documents": []},
            ])

    draft = extract_policy([LABELS + "\nCoverage indications\n" + rule], model=Model(), source="synthetic")
    assert EXPECTED.items() <= draft.items()
    assert draft["criteria"][0]["text"] == rule
    assert cover_fields(LABELS + "\nExamples\nService Code: WRONG") == EXPECTED
    assert "policy_id" not in cover_fields(LABELS + "\nPolicy ID: CONFLICT")


def test_labelled_cover_survives_model_timeout(sessions, user, monkeypatch):
    def timeout(*args, **kwargs):
        raise InferenceTimeout("timeout")

    monkeypatch.setattr(OllamaClient, "generate", timeout)
    admin = user("systemadmin")
    response = admin.post("/api/policies", data={"source": "synthetic"},
                          files={"file": ("policy.pdf", policy_pdf([], LABELS), "application/pdf")})
    assert response.status_code == 202
    assert process_policy_once(sessions)
    draft = admin.get("/api/policies/" + response.json()["id"]).json()
    assert draft["error_code"] == "suggestions_timeout"
    assert EXPECTED.items() <= draft["definition"].items()
    assert draft["definition"]["criteria"] == []


def test_long_policy_retains_failed_batch_and_publishes_only_reviewed_rules(sessions, user, monkeypatch):
    passages = [
        f"For service {page}, the medical record must include a signed referral."
        for page in range(2, 200)
    ]
    passages.append("Emergency care is covered without a referral when immediate treatment is necessary.")
    batches = []

    def classify(self, schema, *, payload, **kwargs):
        rows = payload["excerpts"]
        batches.append([item["page"] for item in rows])
        progress = admin.get(path).json()
        assert progress["extraction_batch"] == len(batches)
        assert progress["extraction_timeout_seconds"] == kwargs["timeout"] == 600 // progress["extraction_batch_count"]
        if len(batches) == 2:
            raise AnalysisUnavailable("Temporary model outage")
        return schema(labels=["C" if item["page"] == 200 else "D" for item in rows])

    monkeypatch.setattr(OllamaClient, "generate", classify)
    admin = user("systemadmin")
    upload = admin.post("/api/policies", data={"source": "public"},
                        files={"file": ("referrals.pdf", policy_pdf(passages), "application/pdf")})
    assert upload.status_code == 202
    path = "/api/policies/" + upload.json()["id"]
    assert process_policy_once(sessions)
    draft = admin.get(path).json()
    assert draft["status"] == "draft"
    assert len(draft["pages"]) == 200
    assert len(batches) >= 3
    assert [page for batch in batches for page in batch] == list(range(2, 201))
    definition = draft["definition"]
    summary = definition["review_summary"]
    assert summary["pages_scanned"] == 200
    assert summary["candidate_count"] == len(passages)
    assert summary["batch_count"] == len(batches)
    assert summary["skipped_batches"] == 0
    assert summary["unclassified_count"] == len(batches[1])
    criteria = definition["criteria"]
    for page, (rule, text) in enumerate(zip(criteria, passages, strict=True), 2):
        assert rule["page"] == page
        assert rule["text"] == text == draft["pages"][page - 1].strip()
        expected = "Coverage" if page == 200 else "Documentation"
        assert rule["category"] == ("Unclassified" if page in batches[1] else expected)

    publish = path + "/publish"
    assert admin.post(publish, json={"revision": draft["revision"], "confirmed": True}).status_code == 422
    selected = [criteria[0], criteria[-1]]
    reviewed = {
        "source": "public", "policy_id": definition["policy_id"], "title": "Referral requirements",
        "version": "1", "plan_id": "TEST",
        "service_codes": ["TEST-2"], "effective_date": "2026-01-01",
        "criteria": [{key: rule[key] for key in ("id", "text", "page")} for rule in selected],
    }
    saved = admin.put(path, json={"revision": draft["revision"], "definition": reviewed})
    assert saved.status_code == 200
    revision = saved.json()["revision"]
    assert admin.post(publish, json={"revision": revision, "confirmed": False}).status_code == 422
    with sessions() as db:
        assert not published_policies(db)
    result = admin.post(publish, json={"revision": revision, "confirmed": True})
    assert result.status_code == 200
    assert result.json()["status"] == "published"
    with sessions() as db:
        policy, = published_policies(db)
        assert policy.service_type == ""
        assert [(rule.page, rule.text) for rule in policy.criteria] == [(2, passages[0]), (200, passages[-1])]

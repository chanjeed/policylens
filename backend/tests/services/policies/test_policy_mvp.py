"""Exercise PDF ingestion through publication in the isolated API test database."""

import json
from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas

from app.libs.ai.model_client import AnalysisUnavailable, InferenceTimeout, OllamaClient
from app.libs.ocr import read_pdf
from app.privacy import dataset_root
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


class ContextOnlyModel:
    def generate(self, schema, **kwargs):
        return schema(criteria=[{"text": "Background.", "page": 1, "required_documents": []}])


def test_criterion_label_without_id_and_wrapped_or_clause():
    pages = ["Background.\nCriterion: Require six weeks of care or\na new deficit.\nMore context.",
             "A criterion with alternatives needs only one pathway.\nCriterion:\nInclude a summary."]
    draft = extract_policy(pages, source="synthetic", model=ContextOnlyModel())
    assert [(r["text"], r["page"]) for r in draft["criteria"]] == [
        ("Require six weeks of care or a new deficit.", 1), ("Include a summary.", 2),
    ]


def test_unlabelled_policy_keeps_model_evidence_and_rejects_list_instructions():
    intro = "Review all requirements below."
    rule = "The submitted record must include a sleep study or a specialist report."

    class Model:
        def generate(self, schema, **kwargs):
            assert "independently testable" in kwargs["instructions"]
            assert kwargs["payload"]["evidence_sentences"] == [{"page": 1, "text": rule, "heading": intro}]
            assert intro in kwargs["payload"]["pages"][0]["text"]
            return schema(criteria=[{"text": text, "page": 1, "required_documents": []}
                                    for text in (intro, rule)])

    draft = extract_policy([intro + "\n" + rule], source="synthetic", model=Model())
    assert [r["text"] for r in draft["criteria"]] == [rule]


def test_no_evidence_hints_still_uses_the_full_page():
    rule = "At least four treatment sessions are necessary."

    class Model:
        def generate(self, schema, **kwargs):
            assert kwargs["payload"]["evidence_sentences"] == []
            assert rule in kwargs["payload"]["pages"][0]["text"]
            return schema(criteria=[{"text": rule, "page": 1, "required_documents": []}])

    draft = extract_policy([rule], source="synthetic", model=Model())
    assert draft["criteria"][0]["text"] == rule


def test_model_classifies_unlabelled_sentences_in_source_order():
    class Model:
        labels = ["clinical", "context", "document"]

        def generate(self, schema, **kwargs):
            choices = kwargs["payload"]["evidence_sentences"]
            assert [item["page"] for item in choices] == [1, 1, 2]
            return schema(labels=self.labels)

    model = Model()
    pages = ["The note specifies a functional goal.\nThe record shows an old injury.",
             "The packet includes a signed\ntreatment plan."]
    draft = extract_policy(pages, source="synthetic", model=model)
    assert [(r["page"], r["text"]) for r in draft["criteria"]] == [
        (1, "The note specifies a functional goal."), (2, "The packet includes a signed treatment plan."),
    ]
    model.labels = ["context"] * 3
    with pytest.raises(AnalysisUnavailable, match="No coverage"):
        extract_policy(pages, source="synthetic", model=model)


def test_easy_pdfs_match_reference_rules_and_pages():
    root = dataset_root() / "synthetic_policies"
    policies = json.loads((root / "policy_manifest.json").read_text())
    assert len(policies) == 20
    for policy in policies:
        file = root / "variants/easy" / policy["path"].split("/")[-1]
        pages = [page.text for page in read_pdf(file.read_bytes())]
        draft = extract_policy(pages, source="synthetic", model=ContextOnlyModel())
        assert [(r["text"], r["page"]) for r in draft["criteria"]] == [
            (r["criterion_text"], r["page"]) for r in policy["criteria"]
        ], file.name


def test_unlabelled_dataset_includes_all_reference_sentences_in_model_options():
    root = dataset_root() / "synthetic_policies"
    policies = json.loads((root / "policy_manifest.json").read_text())

    class Capture:
        def generate(self, schema, **kwargs):
            self.choices = kwargs["payload"]["evidence_sentences"]
            return schema(labels=["clinical"] * len(self.choices))

    for policy in policies:
        file = root / "variants/unlabelled" / policy["path"].split("/")[-1]
        pages = [page.text for page in read_pdf(file.read_bytes())]
        assert all("criteri" not in text.lower() and policy["policy_id"] + "-C" not in text for text in pages)
        model = Capture()
        extract_policy(pages, source="synthetic", model=model)
        options = {(item["page"], item["text"]) for item in model.choices}
        assert all((r["page"], r["criterion_text"]) in options for r in policy["criteria"]), file.name


def test_general_packet_guidance_requires_both_specific_rules_to_be_removed():
    request = "The clinician's note requests an eye exam."
    guidance = "The packet should contain a signed request and supporting documentation."
    attachment = "The packet includes a vision report."

    class Model:
        def generate(self, schema, **kwargs):
            count = len(kwargs["payload"]["evidence_sentences"])
            return schema(labels=["request", "document", "document"][:count])

    for sentences, expected in [([request, guidance], [request, guidance]),
                                ([request, guidance, attachment], [request, attachment])]:
        draft = extract_policy(["\n".join(sentences)], source="synthetic", model=Model())
        assert [rule["text"] for rule in draft["criteria"]] == expected


def test_long_synthetic_label_on_last_page():
    class Model:
        def generate(self, schema, **kwargs):
            return schema(labels=["C"])

    pages = [LABELS, "Coverage indications\nThis must be reviewed."] + [""] * 197
    pages.append("Criterion: Include a\nsigned order.")
    draft = extract_policy(pages, source="synthetic", model=Model())
    assert [(r["page"], r["text"]) for r in draft["criteria"]] == [(200, "Include a signed order.")]


def test_labelled_cover_survives_model_timeout(sessions, user, monkeypatch):
    def timeout(*args, **kwargs):
        raise InferenceTimeout("timeout")

    monkeypatch.setattr(OllamaClient, "generate", timeout)
    admin = user("systemadmin")
    response = admin.post("/api/policies", data={"source": "synthetic"},
                          files={"file": ("policy.pdf", policy_pdf(["Criterion: Include a summary."], LABELS), "application/pdf")})
    assert response.status_code == 202
    assert process_policy_once(sessions)
    draft = admin.get("/api/policies/" + response.json()["id"]).json()
    assert draft["error_code"] == "suggestions_timeout"
    assert EXPECTED.items() <= draft["definition"].items()
    assert draft["definition"]["criteria"][0]["text"] == "Include a summary."
    assert draft["definition"]["criteria"][0]["page"] == 2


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

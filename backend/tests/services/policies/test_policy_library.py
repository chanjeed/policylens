"""Policy library authorization, review, version selection and worker integration."""

from base64 import b64encode
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.database.session import SessionLocal, engine
from app.libs.ai.model_client import AnalysisUnavailable
from app.database.models import Analysis, Audit, PolicyChunk, PolicyVersion, now
from app.services.policies.index import process_index_once, search_index
from app.services.policies.extraction import process_policy_once
from app.services.policies.library import publish, published_policies
from app.services.policies.search import policy_candidates
from app.cli.policy_seed import seed_policies
from app.privacy import dataset_root
from app.workers.processor import claim_job, finish_job, process_once


PDF = dataset_root() / "synthetic_policies/pdf/SYN-001_v1_Lumbar_MRI.pdf"
RULE = {
    "source": "public", "plan_id": "TEST-PLAN", "policy_id": "TEST-LUMBAR", "title": "Lumbar MRI",
    "service_codes": ["TEST-MRI"], "version": "1", "effective_date": "2025-01-01",
    "service_type": "imaging", "criteria": [{"id": "C1", "text": "Requested service is Lumbar MRI.", "page": 3}],
}


def upload(admin, source="public"):
    response = admin.post("/api/policies", data={"source": source}, files={"file": (PDF.name, PDF.read_bytes())})
    assert response.status_code == 202
    assert response.json()["status"] == "pending"
    return "/api/policies/" + response.json()["id"]


def test_admin_and_case_access_are_separate(user):
    admin = user("systemadmin")
    nurse = user("nurse")
    case = user("intake").post("/api/intakes/json", json={"external_id": str(uuid4())}).json()
    assert admin.get("/api/cases").status_code == 403
    assert admin.get("/api/cases/" + case["id"]).status_code == 403
    assert admin.post("/api/intakes/json", json={}).status_code == 403
    assert nurse.get("/api/policies").status_code == 403
    path = upload(admin)
    assert admin.get(path + "/pdf").content == PDF.read_bytes()
    assert nurse.get(path + "/pdf").status_code == 403
    assert nurse.post(path + "/publish", json={"revision": 1, "confirmed": True}).status_code == 403
    assert admin.post("/api/policies", data={"source": "public"}, files={"file": ("bad.pdf", b"bad")}).status_code == 422


@pytest.mark.parametrize("status", ["pending", "draft", "failed", "retired", "published", "extracting"])
def test_delete_edition(sessions, user, status):
    admin = user("systemadmin")
    other = upload(admin)
    with sessions.begin() as db:
        row = PolicyVersion(filename="test.pdf", data=b"test", definition=RULE, status=status)
        db.add(row)
        db.flush()
        key = row.id
        db.add(PolicyChunk(edition=key, profile="test", ordinal=0, page=1, body="test", embedding=[1.0]))
    path = f"/api/policies/{key}"
    url = path + "/delete"
    body = {"revision": 1, "confirmed": True}
    assert user("nurse").post(url, json=body).status_code == 403
    assert admin.post(url, json={"revision": 1}).status_code == 422
    assert admin.post(url, json={**body, "revision": 2}).status_code == 409
    if status in {"published", "extracting"}:
        assert admin.post(url, json=body).status_code == 409
        assert admin.get(path).json()["status"] == status
        return
    assert admin.post(url, json={**body, "confirmed": False}).status_code == 422
    assert admin.post(url, json=body).status_code == 204
    assert admin.post(url, json=body).status_code == 404
    assert admin.get(path + "/pdf").status_code == 404
    assert admin.get(other).is_success
    with sessions() as db:
        assert db.scalar(select(PolicyChunk).where(PolicyChunk.edition == key)) is None
        event = db.scalars(select(Audit).where(Audit.action == "policy_delete", Audit.outcome == "deleted")).one()
        assert event.actor_role == "systemadmin" and event.created_at
        assert event.details == {"policy_version_id": key, "revision": 1, "status": status}


def test_deleted_edition_cannot_be_saved_by_inflight_job(sessions, user):
    user("intake").post("/api/intakes/json", json={"external_id": str(uuid4())})
    with sessions.begin() as db:
        lease = claim_job(db)
    with pytest.raises(ValueError, match="policy_edition_deleted"), sessions.begin() as db:
        finish_job(db, *lease, {"recommendation": "manual_review", "policy": {"path": "library/gone"}})


def test_policy_progress_and_timeout(sessions, user, monkeypatch):
    admin = user("systemadmin")
    path = upload(admin, source="synthetic")
    stages = []

    def timeout(*args, **kwargs):
        assert kwargs["timeout"] == 600
        detail = admin.get(path).json()
        item = admin.get("/api/policies").json()["policies"][0]
        assert detail["extraction_timeout_seconds"] == item["extraction_timeout_seconds"] == 600
        with sessions() as db:
            lease = db.get(PolicyVersion, detail["id"]).lease_until
            assert 1490 < (lease.replace(tzinfo=None) - now().replace(tzinfo=None)).total_seconds() <= 1500
        for field in ("extraction_started_at", "extraction_stage", "extraction_stage_started_at"):
            assert detail[field] == item[field]
        assert "estimated_duration_seconds" not in item
        stages.append(item["extraction_stage"])
        raise httpx.ReadTimeout("test timeout")

    monkeypatch.setattr("app.libs.ai.model_client.OllamaClient._attempt", timeout)
    assert process_policy_once(sessions)
    assert stages == ["analyzing", "retrying"]
    draft = admin.get(path).json()
    assert draft["error_code"] == "suggestions_timeout"
    assert "extraction_stage" not in draft


def test_policy_progress_estimate_uses_only_completed_durations(sessions, user, monkeypatch):
    admin = user("systemadmin")
    path = upload(admin)
    with sessions.begin() as db:
        for seconds in (30, 65, 150, 300):
            db.add(Audit(actor_id="analysis-worker", actor_role="system", action="policy_extract",
                         outcome="completed" if seconds < 300 else "suggestions_timeout",
                         details={"duration_seconds": seconds}))

    def extract(pages, **kwargs):
        assert admin.get(path).json()["estimated_duration_seconds"] == 65
        return RULE

    monkeypatch.setattr("app.services.policies.extraction.extract_policy", extract)
    assert process_policy_once(sessions)
    assert "estimated_duration_seconds" not in admin.get(path).json()


def test_manual_review_and_immutable_publication(sessions, user, monkeypatch):
    def unavailable(*args, **kwargs):
        raise AnalysisUnavailable("Offline test")

    monkeypatch.setattr("app.services.policies.extraction.extract_policy", unavailable)
    monkeypatch.setattr("app.routers.policies.OllamaClient.embed", unavailable)
    admin = user("systemadmin")
    path = upload(admin)
    assert process_policy_once(sessions)
    draft = admin.get(path).json()
    assert draft["status"] == "draft" and draft["error_code"] == "suggestions_unavailable"
    assert "Lumbar" in draft["pages"][0]
    assert admin.post(path + "/search", json={"query": "Lumbar"}).json()["hits"]
    revision = {"revision": draft["revision"]}
    assert admin.post(path + "/publish", json={**revision, "confirmed": True}).status_code == 422
    assert admin.post(path + "/retry", json=revision).status_code == 202
    assert process_policy_once(sessions)
    assert admin.put(path, json={**revision, "definition": RULE}).status_code == 409
    revision = {"revision": admin.get(path).json()["revision"]}
    bad_page = {**RULE, "criteria": [{**RULE["criteria"][0], "page": 199}]}
    assert admin.put(path, json={**revision, "definition": bad_page}).status_code == 422
    saved = admin.put(path, json={**revision, "definition": RULE}).json()
    revision = {"revision": saved["revision"]}
    assert admin.post(path + "/publish", json={**revision, "confirmed": False}).status_code == 422
    with sessions() as db:
        assert not published_policies(db)
    result = admin.post(path + "/publish", json={**revision, "confirmed": True}).json()
    assert result["status"] == "published"
    assert admin.put(path, json={"revision": result["revision"], "definition": RULE}).status_code == 409
    retired = admin.post(path + "/retire", json={"revision": result["revision"]}).json()
    assert retired["status"] == "retired"
    with sessions() as db:
        assert not published_policies(db)
    assert admin.post(path + "/publish", json={"revision": retired["revision"], "confirmed": True}).status_code == 200
    assert {e["action"] for e in admin.get(path).json()["history"]} >= {
        "policy_upload", "policy_extract", "policy_publish", "policy_retire", "policy_edit",
    }


@pytest.mark.parametrize(("version", "next_version"), [("1", "2"), ("v009", "v010"), ("rev", "rev.1")])
def test_upload_new_version(sessions, user, monkeypatch, version, next_version):
    admin = user("systemadmin")
    with sessions.begin() as db:
        base = PolicyVersion(filename="base.pdf", data=b"original", pages=["old"] * 3,
                             definition={**RULE, "version": version})
        db.add(base)
        db.flush()
        publish(db, base)
        key = base.id

    def create(client, parent=key):
        return client.post("/api/policies", data={"source": "public", "base_edition_id": parent},
                           files={"file": (PDF.name, PDF.read_bytes())})

    assert create(user("nurse")).status_code == 403
    assert create(admin, "missing").status_code == 404
    pending = create(admin).json()
    assert pending["definition"]["version"] == next_version
    assert pending["base_edition_id"] == key
    assert pending["definition"]["criteria"] == []
    assert create(admin, pending["id"]).status_code == 409
    path = "/api/policies/" + pending["id"]

    def unavailable(*args, **kwargs):
        raise AnalysisUnavailable("offline")

    monkeypatch.setattr("app.services.policies.extraction.extract_policy", unavailable)
    assert process_policy_once(sessions)
    failed = admin.get(path).json()
    assert failed["definition"]["version"] == next_version
    assert admin.post(path + "/retry", json={"revision": failed["revision"]}).status_code == 202
    monkeypatch.setattr("app.services.policies.extraction.extract_policy", lambda *a, **kw: {
        **RULE, "policy_id": "OTHER", "plan_id": "OTHER", "version": "wrong",
    })
    assert process_policy_once(sessions)
    draft = admin.get(path).json()
    assert draft["definition"] == {**RULE, "version": next_version, "scope": "", "limitations": ""}
    for field, value in (("plan_id", "OTHER"), ("policy_id", "OTHER"), ("source", "synthetic")):
        changed = {**draft["definition"], field: value}
        rejected = admin.put(path, json={"revision": draft["revision"], "definition": changed})
        assert rejected.status_code == 409 and rejected.json()["detail"] == "policy_identity_changed"

    def save_and_publish(number, date):
        fields = {**RULE, "version": number, "effective_date": date}
        saved = admin.put(path, json={"revision": admin.get(path).json()["revision"], "definition": fields}).json()
        assert saved["base_edition_id"] == key
        return admin.post(path + "/publish", json={"revision": saved["revision"], "confirmed": True})

    assert save_and_publish(version, "2026-01-01").json()["detail"] == "duplicate_version"
    assert save_and_publish(next_version, RULE["effective_date"]).json()["detail"] == "duplicate_effective_date"
    result = save_and_publish("custom-3", "2026-01-01").json()
    assert result["status"] == "published" and result["definition"]["version"] == "custom-3"
    original = "/api/policies/" + key
    assert admin.get(original + "/pdf").content == b"original"
    assert admin.get(original).json()["status"] == "published"
    assert admin.post(original + "/retire", json={"revision": admin.get(original).json()["revision"]}).is_success
    assert create(admin).status_code == 202
    with sessions() as db:
        event = db.scalar(select(Audit).where(Audit.action == "policy_upload",
                                               Audit.details["policy_version_id"].as_string() == pending["id"]))
        assert event.details["base_edition_id"] == key


def test_worker_sees_current_version_and_preserves_old_results(sessions, user, monkeypatch):
    monkeypatch.setattr("app.services.policies.extraction.extract_policy", lambda pages, **kwargs: RULE)
    admin, intake = user("systemadmin"), user("intake")

    def review(fields):
        path = upload(admin)
        assert process_policy_once(sessions)
        draft = admin.get(path).json()
        saved = admin.put(path, json={"revision": draft["revision"], "definition": fields}).json()
        return admin.post(path + "/publish", json={"revision": saved["revision"], "confirmed": True})

    def analyze():
        response = intake.post("/api/intakes/json", json={
            "external_id": str(uuid4()), "plan_id": "TEST-PLAN", "service_code": "TEST-MRI",
        })
        assert response.status_code == 202
        assert process_once(sessions)
        with sessions() as db:
            return db.scalar(select(Analysis).where(Analysis.case_id == response.json()["id"]))

    unmatched = analyze()
    assert unmatched.result["policy"] is None
    first = review(RULE).json()
    old = analyze()
    assert old.result["policy"]["version"] == "1"
    assert "public_policy_review_required" in old.result["review_flags"]
    assert review(RULE).json()["detail"] == "duplicate_version"
    assert review({**RULE, "version": "2"}).json()["detail"] == "duplicate_effective_date"
    current = review({**RULE, "version": "2", "effective_date": "2025-03-01"}).json()
    assert analyze().result["policy"]["version"] == "2"
    nurse = user("nurse")
    case_url = f"/api/cases/{old.case_id}"
    pdf_url = case_url + "/policy/pdf"
    params = {"document_version": old.document_version, "record_id": first["id"]}
    info = nurse.get(case_url).json()["applied_policy"]
    assert info == {"id": RULE["policy_id"], "version": "1", "title": RULE["title"], "record_id": first["id"]}
    assert "applied_policy" not in intake.get(case_url).json()
    assert nurse.get(f"/api/cases/{unmatched.case_id}/policy/pdf", params=params).status_code == 404
    assert nurse.get(pdf_url, params={**params, "record_id": current["id"]}).status_code == 404
    assert nurse.get(pdf_url, params={**params, "document_version": old.document_version + 1}).status_code == 409
    for client in (admin, intake, user("provider")):
        assert client.get(pdf_url, params=params).status_code in (403, 404)
    assert nurse.get(f"/api/policies/{first['id']}/pdf").status_code == 403
    for account in (nurse, user("physician"), user("second-physician")):
        pdf = account.get(pdf_url, params=params)
        assert pdf.status_code == 200 and pdf.content == PDF.read_bytes()
        assert pdf.headers["content-type"] == "application/pdf"
        assert "no-store" in pdf.headers["cache-control"]
    with sessions() as db:
        candidates = policy_candidates(policies=published_policies(db), plan_id="TEST-PLAN",
                                       service_code="TEST-MRI", received_at="2025-02-01")
        assert [p.version for p in candidates] == ["1"]
        assert db.get(Analysis, old.id).result["policy"]["version"] == "1"
    assert admin.post(f"/api/policies/{current['id']}/retire", json={"revision": current["revision"]}).is_success
    assert analyze().result["policy"]["version"] == "1"
    assert admin.post(f"/api/policies/{first['id']}/retire", json={"revision": first["revision"]}).is_success
    path = f"/api/policies/{first['id']}"
    body = {"revision": admin.get(path).json()["revision"], "confirmed": True}
    blocked = admin.post(path + "/delete", json=body)
    assert blocked.status_code == 409 and blocked.json()["detail"] == "policy_in_use"
    assert admin.get(path + "/pdf").content == PDF.read_bytes()
    assert nurse.get(pdf_url, params=params).content == PDF.read_bytes()
    assert nurse.get(case_url).json()["applied_policy"] == info
    with sessions() as db:
        events = db.scalars(select(Audit).where(Audit.action == "case_policy_pdf", Audit.case_id == old.case_id)).all()
        assert {e.outcome for e in events} == {"allowed", "denied"}
        assert all(e.details["policy_version_id"] == first["id"] for e in events if e.outcome == "allowed")


def test_case_policy_rejects_draft_and_mismatched_analysis(sessions, user):
    case_id = user("intake").post("/api/intakes/json", json={
        "external_id": str(uuid4()), "plan_id": "TEST-PLAN", "service_code": "TEST-MRI",
    }).json()["id"]
    nurse = user("nurse")
    url = f"/api/cases/{case_id}"
    version = nurse.get(url).json()["document_version"]
    with sessions.begin() as db:
        row = PolicyVersion(filename="draft.pdf", data=b"private draft", definition=RULE, status="draft")
        db.add(row)
        db.flush()
        record_id = row.id
        snapshot = {"id": RULE["policy_id"], "version": RULE["version"],
                    "plan_id": RULE["plan_id"], "path": f"library/{record_id}"}
        db.add(Analysis(case_id=case_id, document_version=version, result={"policy": snapshot}))
    params = {"record_id": record_id, "document_version": version}
    assert nurse.get(url).json()["applied_policy"] is None
    assert nurse.get(url + "/policy/pdf", params=params).status_code == 404
    with sessions.begin() as db:
        row = db.get(PolicyVersion, record_id)
        row.definition = {**RULE, "version": "2"}
        row.pages = ["Cover", "Scope", "Requested service is Lumbar MRI."]
        publish(db, row)
    assert nurse.get(url).json()["applied_policy"] is None
    assert nurse.get(url + "/policy/pdf", params=params).status_code == 404


def test_worker_sends_registered_rule_without_policy_search(sessions, user, monkeypatch):
    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "sqlite://")
    monkeypatch.setattr("app.services.policies.extraction.extract_policy", lambda pages, **kwargs: RULE)
    admin = user("systemadmin")
    path = upload(admin)
    assert process_policy_once(sessions)
    revision = admin.get(path).json()["revision"]
    assert admin.post(path + "/publish", json={"revision": revision, "confirmed": True}).is_success

    criteria = []

    def record_request(self, schema, *, payload, **kwargs):
        criteria.extend(payload["criteria"])
        return schema(findings=[])

    monkeypatch.setattr("app.libs.ai.model_client.OllamaClient.generate", record_request)
    batches = []

    def embed(self, texts, **kwargs):
        batches.append(texts)
        return [[0.5, 0.5] for text in texts]

    monkeypatch.setattr("app.libs.ai.model_client.OllamaClient.embed", embed)
    assert admin.get(path).json()["index_status"] == "queued"
    assert process_index_once(sessions)
    assert not process_index_once(sessions)
    assert admin.get(path).json()["index_status"] == "ready"
    batches.clear()
    assert admin.post(path + "/search", json={"query": "Lumbar"}).json()["mode"] == "Hybrid · saved index"
    assert batches == [["Lumbar"]]
    batches.clear()
    clinical = dataset_root() / "synthetic_policies/evaluation/attachments/CASE-SYN-001-A.pdf"
    request = user("intake").post("/api/intakes/json", json={
        "external_id": str(uuid4()), "plan_id": "TEST-PLAN", "service_code": "TEST-MRI",
        "documents": [{"filename": clinical.name, "content_base64": b64encode(clinical.read_bytes()).decode()}],
    })
    assert request.status_code == 202
    assert process_once(sessions)
    detail = user("nurse").get("/api/cases/" + request.json()["id"]).json()
    assert detail["criteria"][0]["policy_page"] == 3
    assert detail["applied_policy"]["record_id"] == path.split("/")[-1]
    assert criteria[0]["rule"] == RULE["criteria"][0]["text"]
    assert "policy_excerpts" not in criteria[0]
    assert len(batches) == 1
    assert "Verification of the request" not in str(batches)
    with sessions() as db:
        result = db.scalars(select(Analysis)).one().result
        assert "policy_search" not in result
        assert result["criteria"][0]["policy_page"] == 3
        assert result["recommendation"] == "manual_review"


def test_seed_preserves_edits_and_stages_cms(sessions):
    with sessions.begin() as db:
        count = seed_policies(db, dataset_root())
        assert count >= 20 and len(published_policies(db)) == 20
        rows = db.scalars(select(PolicyVersion)).all()
        drafts = [r for r in rows if r.definition["source"] == "cms"]
        assert all(r.status == "draft" and r.pages for r in drafts)
        first = next(r for r in rows if r.status == "published")
        first.status, first.effective_key = "retired", None
    with sessions.begin() as db:
        assert seed_policies(db, dataset_root()) == 0
        assert len(published_policies(db)) == 19


def test_retry_retirement_and_model_change(sessions, user, monkeypatch):
    admin = user("systemadmin")
    monkeypatch.setattr("app.services.policies.extraction.extract_policy", lambda pages, **kwargs: RULE)
    path = upload(admin)
    assert process_policy_once(sessions)
    assert not process_index_once(sessions)
    draft = admin.get(path).json()
    published = admin.post(path + "/publish", json={"revision": draft["revision"], "confirmed": True}).json()

    def offline(self, texts, **kwargs):
        raise AnalysisUnavailable("Offline")

    monkeypatch.setattr("app.libs.ai.model_client.OllamaClient.embed", offline)
    assert process_index_once(sessions)
    assert not process_index_once(sessions)
    assert admin.get(path).json()["index_status"] == "retrying"
    with sessions.begin() as db:
        assert db.scalar(select(PolicyChunk)) is None
        db.get(PolicyVersion, draft["id"]).index_due_at = now()
    monkeypatch.setattr("app.libs.ai.model_client.OllamaClient.embed", lambda self, texts, **kw: [[1., 0.] for _ in texts])
    assert process_index_once(sessions)
    with sessions() as db:
        hits = search_index(db, draft["id"], ["request"], [[1., 0.]], pages={3})[0]
        assert hits and {hit.page for hit in hits} == {3}
        assert search_index(db, "other-edition", ["request"], [[1., 0.]]) is None
        assert search_index(db, draft["id"], ["request"], [[1., 0.]], pages={199}) is None
    monkeypatch.setenv("POLICYLENS_EMBED_MODEL", "another-model")
    assert admin.get(path).json()["index_status"] == "queued"
    assert process_index_once(sessions)
    assert admin.get(path).json()["index_status"] == "ready"
    revision = admin.get(path).json()["revision"]
    assert revision == published["revision"] + 1  # Only the test's ORM update advanced the revision.
    retired = admin.post(path + "/retire", json={"revision": revision}).json()
    assert admin.get(path).json()["index_status"] == "inactive"
    assert not process_index_once(sessions)
    assert admin.post(path + "/publish", json={"revision": retired["revision"], "confirmed": True}).is_success
    assert admin.get(path).json()["index_status"] == "ready"
    assert not process_index_once(sessions)


def test_saved_ranking_with_configured_database(sessions):
    # Exercise native pgvector in the migrated Compose test DB. Closing this
    # session rolls back both test editions without modifying the catalog.
    from app.services.policies.index import profile

    factory = SessionLocal if engine.dialect.name == "postgresql" else sessions
    with factory() as db:
        for label in ("other", "target"):
            row = PolicyVersion(filename="sample.pdf", data=b"", definition={}, pages=[], status="published")
            db.add(row)
            db.flush()
            for i, body in enumerate(("signed referral", "clinical history")):
                db.add(PolicyChunk(edition=row.id, ordinal=i, profile=profile(), page=i + 1,
                                   body=label + " " + body, embedding=[[1., 0.], [0., 1.]][i]))
        db.flush()
        hits = search_index(db, row.id, ["referral", "history"], [[1., 0.], [0., 1.]])
        assert [group[0].text for group in hits] == ["target signed referral", "target clinical history"]
        assert all(hit.document_id == row.id for group in hits for hit in group)


def test_copy_published_edition_without_extraction(sessions, user):
    admin = user("systemadmin")
    with sessions.begin() as db:
        base = PolicyVersion(filename=PDF.name, data=PDF.read_bytes(), pages=["Cover", "Scope", "Criterion"],
                             definition=RULE)
        db.add(base)
        db.flush()
        publish(db, base)
        key = base.id
    path = f"/api/policies/{key}"
    original = admin.get(path).json()
    revision = {"revision": original["revision"]}
    assert user("nurse").post(path + "/copy", json=revision).status_code == 403
    assert admin.post(path + "/copy", json={}).status_code == 422
    assert admin.post(path + "/copy", json={"revision": original["revision"] + 1}).status_code == 409
    assert admin.post("/api/policies/missing/copy", json=revision).status_code == 404
    response = admin.post(path + "/copy", json=revision)
    assert response.status_code == 201
    copy = response.json()
    assert copy["id"] != key and copy["base_edition_id"] == key
    assert copy["status"] == "draft" and copy["filename"] == PDF.name
    assert copy["definition"] == {**original["definition"], "effective_date": "", "version": "2"}
    draft = "/api/policies/" + copy["id"]
    assert admin.get(draft).json()["pages"] == original["pages"]
    assert admin.get(draft + "/pdf").content == PDF.read_bytes()
    assert not process_policy_once(sessions)
    assert admin.post(draft + "/copy", json={"revision": copy["revision"]}).status_code == 409
    assert admin.post(draft + "/publish", json={"revision": copy["revision"], "confirmed": True}).status_code == 422
    assert admin.post(path + "/copy", json=revision).json()["definition"]["version"] == "3"
    fields = {**copy["definition"], "effective_date": "2026-02-01",
              "criteria": [{**RULE["criteria"][0], "text": "Corrected criterion"}]}
    rejected = admin.put(draft, json={"revision": copy["revision"], "definition": {**fields, "source": "synthetic"}})
    assert rejected.status_code == 409 and rejected.json()["detail"] == "policy_identity_changed"
    saved = admin.put(draft, json={"revision": copy["revision"], "definition": fields}).json()
    assert admin.post(draft + "/publish", json={"revision": saved["revision"], "confirmed": False}).status_code == 422
    published = admin.post(draft + "/publish", json={"revision": saved["revision"], "confirmed": True}).json()
    assert published["status"] == "published"
    assert published["definition"]["criteria"][0]["text"] == "Corrected criterion"
    assert admin.get(path).json() == original
    retired = admin.post(path + "/retire", json=revision).json()
    assert admin.post(path + "/copy", json={"revision": retired["revision"]}).status_code == 409
    with sessions() as db:
        event = db.scalar(select(Audit).where(Audit.action == "policy_copy",
                                               Audit.details["policy_version_id"].as_string() == copy["id"]))
        assert event.actor_role == "systemadmin" and event.details["base_edition_id"] == key

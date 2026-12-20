"""Local synthetic review scenarios. Run via the demo targets in the Makefile."""

from base64 import b64encode
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import time
from textwrap import wrap

from pypdf import PdfReader
from sqlalchemy import delete, func, select, text

from app.cli.patient_seed import SERVICES, _insert_missing
from app.database.models import (
    Analysis, Audit, Case, Decision, Document, FeedbackCandidate, InformationRequest,
    HistoricalDecision, Job, Patient, PolicyVersion, ReviewerNote, Submission, now,
)
from app.database.session import SessionLocal, engine
from app.database.models.cases import CaseNumberCounter
from app.privacy import dataset_root
from app.services.audit import audit
from app.services.auth import demo_accounts_enabled, get_principal
from app.services.cases import decision_rules
from app.workflows.case_decision import decide


SCENARIOS = {
    "MRI-1042": (2, "Nurse: select conservative care summary and generate an AI draft"),
    "MRI-1043": (168, "Second physician: review the first signature"),
    "MRI-1044": (36, "Physician: inspect the applied policy edition"),
    "MRI-1045": (12, "Nurse: verify citations and approve"),
}
CHILDREN = (ReviewerNote, InformationRequest, Submission, Decision, Job, Analysis, Document)
TABLES = [model.__tablename__ for model in (CaseNumberCounter, Case, *CHILDREN, FeedbackCandidate)]
PROVIDER = "provider-demo"
ACTOR = "review-demo"
LEGACY_TARGETS = {
    f"demo-ai-{i:03}-{suffix}": f"CASE-SYN-{i:03}-{suffix}"
    for i in range(1, 12) for suffix in ("ABCF" if i <= 7 else "ABC")
}
# Keep six negative, five incomplete and four conflicting packets alongside A.
# SYN-011-A also has insufficient evidence.
AI_TARGETS = {
    f"demo-ai-{i:03}-{suffix}": f"CASE-SYN-{i:03}-{suffix}"
    for suffix, policies in (
        ("A", range(1, 12)), ("B", range(1, 7)), ("C", range(1, 6)), ("F", range(1, 5)),
        ("D", (1,)), ("K", (2, 3, 4, 5, 7, 8, 9, 10)), ("EDGE01", range(1, 6)),
    ) for i in policies
}
RECHECK = {"demo-ai-003-A", "demo-ai-004-A", "demo-ai-007-A"}
# Synthetic portal metadata, not diagnoses inferred from the clinical notes.
DEMO_DIAGNOSES = {
    "001": "M54.50", "002": "H25.9", "003": "M17.9", "004": "M54.16",
    "005": "G81.10", "006": "G47.33", "007": "R09.02", "008": "Z99.3",
    "009": "L97.919", "010": "M25.561", "011": "M25.519",
}
DIAGNOSIS_GAPS = {f"demo-ai-{i:03}-F" for i in range(1, 5)}


def diagnosis_codes(key):
    if key in DIAGNOSIS_GAPS:
        return []
    # This synthetic note explicitly describes non-radiating low back pain.
    if key == "demo-ai-004-B":
        return ["M54.50"]
    return [DEMO_DIAGNOSES[key.split("-")[2]]]


# Historical authorizations are independent of the current review and survive resets.
PATIENTS = {
    "MRI-1042": ("1978-03-12", "Female", [
        ("2025-08-14", "SYN-SVC-010", "approved", "The initial physical therapy plan was documented."),
        ("2025-10-21", "SYN-SVC-001", "denied", "The prior request lacked a conservative care summary."),
    ]),
    "MRI-1043": ("1963-07-09", "Male", [
        ("2025-05-19", "SYN-SVC-001", "approved", "The previous episode met the imaging criteria."),
        ("2025-09-08", "SYN-SVC-010", "partial", "Six of ten requested visits were supported by the treatment plan."),
    ]),
    "MRI-1044": ("1984-02-28", "Female", [
        ("2025-04-03", "SYN-SVC-001", "denied", "The signed request note was missing."),
        ("2025-04-17", "SYN-SVC-001", "approved", "The resubmission included the signed note and care summary."),
    ]),
    "MRI-1045": ("1971-06-15", "Male", [
        ("2025-11-06", "SYN-SVC-010", "approved", "The treatment plan included measurable therapy goals."),
    ]),
}


def member_id(ref):
    return f"review-demo-{ref[-4:]}"


def seed_patient_history(db):
    patients, decisions = {}, {}
    for ref in SCENARIOS:
        birth, gender, history = PATIENTS[ref]
        member = member_id(ref)
        patients[member] = {
            "id": member, "first_name": "Synthetic", "last_name": f"Example{ref[-4:]}",
            "birth_date": date.fromisoformat(birth), "gender": gender,
        }
        for day, code, outcome, reason in history:
            key = f"{member}-{day}"
            decisions[key] = {
                "id": key, "patient_id": member, "service_code": code, "service_name": SERVICES[code],
                "decision": outcome, "reason": reason,
                "decision_date": datetime.fromisoformat(day).replace(tzinfo=UTC),
            }
    # The directory importer rejects conflicting IDs instead of overwriting records.
    added = _insert_missing(db, Patient.__table__, patients)
    prior = _insert_missing(db, HistoricalDecision.__table__, decisions)
    if added or prior:
        audit(db, actor_id=ACTOR, actor_role="system", action="demo_patient_seed",
              outcome="synthetic", details={"profiles": added, "historical_decisions": prior})


def editions(db):
    versions = [row for row in db.scalars(select(PolicyVersion).where(
        PolicyVersion.status.in_(("published", "retired")),
    )) if row.definition.get("policy_id") == "SYN-001"
        and row.definition.get("plan_id") == "DEMO-HEALTH"
        and row.definition.get("source") == "synthetic"]
    published = [row for row in versions if row.status == "published"]
    current = max(published, key=lambda row: row.definition["effective_date"], default=None)
    previous = next((row for row in versions if row.status == "retired"
                     and row.definition["version"] == "1"), None)
    return current, previous


def evidence(db, case, edition, sample, root):
    data = (root / sample["attachment"]).read_bytes()
    document = Document(case_id=case.id, version=1, filename="clinical-note.pdf",
                        data=data, sha256=sha256(data).hexdigest())
    db.add(document)
    db.flush()
    pages = [{"document_id": document.id, "page": number, "text": page.extract_text()}
             for number, page in enumerate(PdfReader(BytesIO(data)).pages, 1)]
    policy = edition.definition
    rules = {rule["id"]: rule for rule in policy["criteria"]}
    expected = sample["expected_criteria"]
    recommendation = sample["expected_recommendation"]
    if rules.keys() != {item["criterion_id"] for item in expected}:
        if edition.status != "retired":
            raise ValueError("The published rules no longer match the synthetic review cases.")
        # A prior extraction can split a single pathway into several rules.
        # Never transfer an approval to criteria that were not labelled.
        expected = [{"criterion_id": key, "result": "unclear", "citation": None} for key in rules]
        recommendation = "pend_for_review"
        case.status = "needs_review"
    criteria = []
    for item in expected:
        rule = rules[item["criterion_id"]]
        quote = item["citation"]
        criteria.append({
            "criterion_id": rule["id"], "criterion_text": rule["text"], "policy_page": rule["page"],
            "required_documents": rule.get("required_documents", []),
            "supporting_policy_pages": rule.get("supporting_pages", []),
            "result": item["result"],
            "citation": {"document_id": document.id, "page": quote["page"],
                         "excerpt": quote["excerpt"]} if quote else None,
        })
    result = {
        "recommendation": recommendation, "criteria": criteria,
        "pages": pages, "missing_fields": [], "review_flags": [], "fixture": sample["case_id"],
        "policy": {"id": case.policy_id, "version": policy["version"], "plan_id": case.plan_id,
                   "path": f"library/{edition.id}", "title": policy["title"], "source": "synthetic"},
    }
    db.add(Analysis(case_id=case.id, document_version=1, result=result))
    return result


def nurse_can_approve(db):
    nurse = get_principal(db, "nurse")
    return nurse is not None and nurse.permits("approve_clear")


def seed(db, existing, *, fixed_numbers=False):
    current, previous = editions(db)
    if not current:
        raise ValueError("Publish the synthetic SYN-001 policy first. See README section 4.")
    # Also repair previously seeded cases without replacing their IDs or signatures.
    seed_patient_history(db)
    root = dataset_root() / "synthetic_policies"
    samples = {row["case_id"]: row for row in json.loads(
        (root / "evaluation/labelled_cases.json").read_text(encoding="utf-8")
    )}
    start = now()
    for ref, (hours, _) in SCENARIOS.items():
        if ref in existing:
            continue
        gap = ref == "MRI-1042"
        second = ref == "MRI-1043"
        edition = previous if ref == "MRI-1044" and previous else current
        sample = samples["CASE-SYN-001-E" if gap else "CASE-SYN-001-A"]
        deadline = start + timedelta(hours=hours)
        expedited = hours <= 72
        case = Case(
            number=int(ref.removeprefix("MRI-")) if fixed_numbers else None,
            external_id=ref, provider_id=PROVIDER, member_id=member_id(ref),
            service_code=sample["service_code"], plan_id=sample["plan_id"], policy_id=sample["policy_id"],
            assigned_to="nurse" if ref == "MRI-1045" else None,
            estimated_cost=int(os.getenv("POLICYLENS_HIGH_COST_THRESHOLD", "10000")) if second else 1500,
            status="needs_review" if gap else "ready", urgency="expedited" if expedited else "standard",
            deadline_at=deadline, received_at=deadline - timedelta(hours=72 if expedited else 168),
        )
        db.add(case)
        db.flush()
        result = evidence(db, case, edition, sample, root)
        audit(db, actor_id=ACTOR, actor_role="system", action="demo_seed",
              case_id=case.id, outcome="synthetic", details={"reference": ref})
        db.flush()
        if second:
            decide(db, case_id=case.id, reviewer_id="physician", reviewer_role="physician",
                   outcome="approved", reason="All required evidence is present.", document_version=1)
            if case.status != "awaiting_second_review":
                raise ValueError("Second review is unavailable.")
        if ref == "MRI-1045" and nurse_can_approve(db):
            blocker = decision_rules.nurse_approval_blocker(db, case, "nurse", result)
            if blocker:
                raise ValueError(f"Nurse approval unavailable: {blocker}")


def remove(db, ids):
    if not ids:
        return
    if db.scalar(select(Job.id).where(Job.case_id.in_(ids), Job.status.in_(("queued", "running")))):
        raise ValueError("Wait for pending analysis jobs to finish.")
    decisions = select(Decision.id).where(Decision.case_id.in_(ids))
    db.execute(delete(FeedbackCandidate).where(FeedbackCandidate.decision_id.in_(decisions)))
    for model in CHILDREN:
        db.execute(delete(model).where(model.case_id.in_(ids)))
    db.execute(delete(Case).where(Case.id.in_(ids)))
    audit(db, actor_id=ACTOR, actor_role="system", action="demo_reset", outcome="removed",
          details={"count": len(ids)})


def snapshot(db, count, *, library=False):
    """Compare row versions on both sides of pg_dump, including edits to child rows."""
    if db.scalar(text("SELECT count(*) FROM cases")) != count:
        raise ValueError("Case count changed. Check make demo-status before replacing cases.")
    digest = sha256()
    for table in TABLES + (["policy_versions", "policy_chunks"] if library else []):
        for row in db.execute(text(f"SELECT ctid, xmin FROM {table} ORDER BY ctid")):
            digest.update(f"{table}/{row[0]}/{row[1]}\n".encode())
    return digest.hexdigest()


def lock_demo(db, library):
    if not demo_accounts_enabled():
        raise ValueError("This command requires local demo accounts.")
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        if library:
            db.execute(text("LOCK TABLE policy_versions, policy_chunks IN SHARE ROW EXCLUSIVE MODE"))
        db.execute(text(f"LOCK TABLE {', '.join(TABLES)} IN SHARE ROW EXCLUSIVE MODE"))


def apply(db, action, count=None, stamp=None, *, library=False, fixed_numbers=False):
    if action not in {"seed", "reset", "replace"}:
        raise ValueError("Unknown demo action.")
    lock_demo(db, library)
    if action == "replace":
        if not stamp or snapshot(db, count, library=library) != stamp:
            raise ValueError("Data changed during backup. Run make demo-status and retry.")
        remove(db, set(db.scalars(select(Case.id))))
        db.execute(delete(CaseNumberCounter))
        if library:
            import policy_demo
            policy_demo.reset_library(db)
        seed(db, set())
        return

    markers = dict(db.execute(select(Audit.case_id, Audit.details).where(
        Audit.actor_id == ACTOR, Audit.action == "demo_seed",
    )).all())
    rows = db.scalars(select(Case)).all()
    managed = {}
    members = {member_id(ref) for ref in SCENARIOS}
    for case in rows:
        ref = case.external_id
        if ref not in SCENARIOS and case.id not in markers:
            if case.member_id in members:
                raise ValueError("A non-demo case uses a reserved demo member ID. No changes made.")
            continue
        if (ref not in SCENARIOS or case.provider_id != PROVIDER
                or case.member_id != member_id(ref)
                or markers.get(case.id, {}).get("reference") != ref):
            raise ValueError("A demo reference conflicts with an existing case. No changes made.")
        managed[ref] = case.id
    if action == "reset":
        ids = set(managed.values())
        if fixed_numbers:
            numbers = {int(ref.removeprefix("MRI-")) for ref in SCENARIOS}
            for case in rows:
                if case.number in numbers and case.id not in ids:
                    raise ValueError(f"{case.case_number} belongs to another case. Reset cancelled.")
            # Explicit numbers bypass the normal allocator on a fresh database.
            db.execute(text("""
                INSERT INTO case_number_counter (id, last_number) VALUES (1, :highest)
                ON CONFLICT (id) DO UPDATE SET last_number = excluded.last_number
                WHERE case_number_counter.last_number < excluded.last_number
            """), {"highest": max(numbers)})
        for case in rows:
            links = set(case.separate_from or [])
            if case.merged_into:
                links.add(case.merged_into)
            if (links - ids if case.id in ids else links & ids):
                raise ValueError("A demo case is linked to a non-demo case. Reset cancelled.")
        remove(db, ids)
        managed.clear()
    seed(db, managed, fixed_numbers=fixed_numbers)


def apply_all(db, action, data, count=None, stamp=None):
    """Let the caller commit the two exercises together or roll back both."""
    import policy_demo

    if action == "reset":
        apply(db, "replace", count, stamp, library=True)
    else:
        policy_demo.apply(db, action, data)
        apply(db, action)
        policy_demo.status(db)


FRONT = {
    1046: ("fax", "002"), 1047: ("portal", "003"), 1048: ("fax", "007"),
    1049: ("fhir", "008"), 1050: ("portal", "009"), 1051: ("portal", "004"),
}
RETIRED = {"demo-ai-001-A", "demo-ai-001-B"}


def migrate_front(db, count, stamp):
    lock_demo(db, True)
    if snapshot(db, count, library=True) != stamp:
        raise ValueError("Cases changed during backup.")
    rows = db.scalars(select(Case)).all()
    ids = {c.id for c in rows if c.number in FRONT}
    if len(ids) != len(FRONT):
        raise ValueError("Expected six original MRI cases.")
    for c in rows:
        if c.id not in ids:
            if c.merged_into in ids or ids.intersection(c.separate_from or []):
                raise ValueError("Another case links to this demo.")
            continue
        channels = db.scalars(select(Submission.channel).where(Submission.case_id == c.id)).all()
        if (c.provider_id != PROVIDER or c.service_code != "SYN-SVC-001"
                or c.merged_into or c.separate_from or channels != [FRONT[c.number][0]]
                or c.document_version != (2 if c.number in (1047, 1050, 1051) else 1)
                or c.status != {1047: "approved", 1050: "ready"}.get(c.number, "needs_review")
                or (c.number >= 1050 and c.external_id != f"demo-ai-001-{'A' if c.number == 1050 else 'B'}")
                or db.scalar(select(ReviewerNote.id).where(ReviewerNote.case_id == c.id))):
            raise ValueError("Unexpected MRI cohort. Migration cancelled.")
    remove(db, ids)


def front_pdf(number, policy):
    from reportlab.pdfgen.canvas import Canvas

    channel, code = FRONT[number]
    lines = ["Synthetic clinician request", f"Member ID: SYN-MEMBER-{number}",
             f"Service code: SYN-SVC-{code}", "Plan ID: DEMO-HEALTH",
             f"Diagnosis codes: {DEMO_DIAGNOSES[code]}", f"Requested service: {policy['title']}.",
             "Recorded observation", policy["negative" if number == 1051 else "positive"]]
    if number == 1050:
        lines[-1] = "The wound was measured at two visits. At visit one it measured 3 cm. At visit two it measured 2 cm."
    if channel == "portal":
        lines.extend(["Packet manifest", f"Included supporting document: {policy['document']}."])
    data = BytesIO()
    pdf = Canvas(data, pagesize=(612, 792), invariant=1)
    pdf.setFont("Helvetica", 16)
    for index, line in enumerate(part for line in lines for part in wrap(line, 62, break_on_hyphens=False)):
        pdf.drawString(40, 750 - index * 36, line)
    pdf.save()
    return data.getvalue()


def seed_front(db):
    from app.workflows.case_intake import intake_fax, intake_json

    policies = json.loads((dataset_root() / "synthetic_policies/policies.json").read_text())
    catalog = {f"{row['number']:03}": row for row in policies}
    existing = {c.id: c for c in db.scalars(select(Case))}
    by_number = {c.number: c for c in existing.values()}
    added = 0
    for number, (channel, code) in FRONT.items():
        key = f"demo-front-{number}"
        current = by_number.get(number)
        if current:
            if (current.external_id != key or current.provider_id != PROVIDER or not db.scalar(
                    select(Audit.id).where(Audit.case_id == current.id, Audit.actor_id == ACTOR,
                                           Audit.action == "demo_front_seed"))):
                raise ValueError(f"Reserved number {number} occupied. Check the original MRI cohort before migration.")
            continue
        if channel == "fax":
            case = intake_fax(db, provider_id=PROVIDER, actor_id=ACTOR, external_id=key,
                              filename="fax.pdf", data=front_pdf(number, catalog[code]))
        else:
            documents = []
            if channel == "portal":
                data = front_pdf(number, catalog[code])
                documents.append({"filename": "clinical-note.pdf", "content_base64": b64encode(data).decode()})
            case = intake_json(db, provider_id=PROVIDER, actor_id=ACTOR, channel=channel, payload={
                "submission_id": key, "external_id": key, "member_id": f"SYN-MEMBER-{number}",
                "service_code": f"SYN-SVC-{code}", "plan_id": "DEMO-HEALTH",
                "diagnosis_codes": [DEMO_DIAGNOSES[code]], "documents": documents,
            })
        if case.id in existing or case.external_id != key:
            raise ValueError("Existing intake conflicts with demo.")
        case.number = number
        audit(db, actor_id=ACTOR, actor_role="system", action="demo_front_seed",
              case_id=case.id, outcome="synthetic", details={"number": number})
        db.flush()
        added += 1
    return added


def finish_front(db):
    from app.core.time import utc
    from app.services.information_requests.commands import save_request

    cases = db.scalars(select(Case).where(Case.number.in_(FRONT)).order_by(Case.number).with_for_update()).all()
    if len(cases) != len(FRONT):
        raise ValueError("Missing demo cases.")
    for case in cases:
        if (case.provider_id != PROVIDER or case.external_id != f"demo-front-{case.number}"
                or not db.scalar(select(Audit.id).where(Audit.case_id == case.id,
                              Audit.actor_id == ACTOR, Audit.action == "demo_front_seed"))):
            raise ValueError("Unexpected demo identity.")
        if case.document_version != 1:
            continue
        job = db.scalar(select(Job.status).where(Job.case_id == case.id, Job.document_version == 1))
        if job in ("queued", "running"):
            return False
        if job != "completed":
            raise ValueError(f"Check analysis job for {case.case_number}.")
    for case in cases:
        if (case.number not in (1047, 1048) or case.document_version != 1 or case.assigned_to
                or case.status not in ("ready", "needs_review")
                or any(db.scalar(select(model.id).where(model.case_id == case.id))
                       for model in (Decision, InformationRequest, ReviewerNote))):
            continue
        if case.number == 1047:
            for reviewer in ("demo-physician-1", "demo-physician-2"):
                decide(db, case_id=case.id, reviewer_id=reviewer, reviewer_role="physician",
                       outcome="approved", reason="Simulated review: eight weeks of conservative care and knee report documented.",
                       document_version=1)
                if case.status != "awaiting_second_review":
                    break
        else:
            save_request(db, case_id=case.id, actor_id="demo-nurse", actor_role="nurse",
                         message="Please provide the oxygen assessment report.", due_at=utc(case.deadline_at),
                         requires_pdf=True, document_version=1, revision=0, action="send", confirmed=True)
    return True


def prepare_demo(db, *, showcase=False):
    """Reset scripted cases and fill missing AI submissions in one transaction."""
    apply(db, "reset", fixed_numbers=True)
    if db.scalar(select(Submission.id).where(
        Submission.provider_id == PROVIDER, Submission.channel == "portal",
        Submission.request_key.in_(LEGACY_TARGETS.keys() - AI_TARGETS.keys()),
    )):
        raise ValueError("Legacy demo cases detected. Run make demo-rebalance first.")
    if showcase:
        return seed_front(db) + seed_ai(db, skip=RETIRED)
    return seed_ai(db)


def seed_ai(db, *, skip=()):
    """Run under the case table locks. Receipts survive job failures."""
    from app.workflows.case_intake import intake_json

    existing = db.execute(select(Submission.request_key, Submission.external_id).where(
        Submission.provider_id == PROVIDER, Submission.channel == "portal",
        Submission.request_key.in_(AI_TARGETS.keys()),
    )).all()
    missing = AI_TARGETS.copy()
    for key, reference in existing:
        if key != reference:
            raise ValueError(f"Conflicting demo submission {key}.")
        del missing[key]
    for key in skip:
        missing.pop(key, None)
    if not missing:
        return 0
    root = dataset_root() / "synthetic_policies"
    samples = {row["case_id"]: row for filename in ("labelled_cases.json", "edge_cases.json")
               for row in json.loads((root / "evaluation" / filename).read_text(encoding="utf-8"))}
    published = {d["policy_id"] for d in db.scalars(select(PolicyVersion.definition).where(
        PolicyVersion.status == "published",
    )) if d.get("source") == "synthetic" and d.get("plan_id") == "DEMO-HEALTH"}
    for key, sample_id in missing.items():
        sample = samples[sample_id]
        if sample["policy_id"] not in published:
            raise ValueError(f"Missing published policy {sample['policy_id']}.")
        data = (root / sample["attachment"]).read_bytes()
        case = intake_json(db, provider_id=PROVIDER, actor_id=ACTOR, payload={
            "submission_id": key, "external_id": key, "member_id": key,
            "diagnosis_codes": diagnosis_codes(key),
            "plan_id": sample["plan_id"], "policy_id": sample["policy_id"],
            "service_code": sample["service_code"],
            "urgency": "expedited" if key.endswith("-B") else "standard",
            "documents": [{"filename": "clinical-note.pdf", "content_base64": b64encode(data).decode()}],
        })
        if case.external_id != key:
            raise ValueError(f"Conflicting demo reference {key}.")
    return len(missing)


def rebalance(db, count, stamp):
    """Migrate only the complete old cohort after verifying the backup snapshot."""
    from app.services.cases.analysis_jobs import queue_analysis

    lock_demo(db, True)
    if not stamp or snapshot(db, count, library=True) != stamp:
        raise ValueError("Data changed during backup. Run make demo-rebalance again.")
    cohort = dict(db.execute(select(Submission.request_key, Case).join(Case).where(
        Submission.provider_id == PROVIDER, Submission.channel == "portal",
        Submission.request_key.in_(LEGACY_TARGETS.keys() | AI_TARGETS.keys()),
    )).all())
    if cohort.keys() == AI_TARGETS.keys() or (
        cohort.keys() == AI_TARGETS.keys() - RETIRED
        and db.scalar(select(func.count()).select_from(Case).where(
            Case.provider_id == PROVIDER, Case.external_id.in_([f"demo-front-{n}" for n in FRONT]),
        )) == len(FRONT)
    ):
        return 0
    if cohort.keys() != LEGACY_TARGETS.keys():
        raise ValueError("Expected the complete legacy demo cohort. No cases changed.")
    retired = LEGACY_TARGETS.keys() - AI_TARGETS.keys()
    affected = {cohort[key].id for key in retired | RECHECK}
    if len(affected) != 17:
        raise ValueError("Demo cases overlap.")
    for model in (Decision, ReviewerNote, InformationRequest):
        if db.scalar(select(model.id).where(model.case_id.in_(affected))):
            raise ValueError("Demo case has reviewer activity. Migration cancelled.")
    for row in db.scalars(select(Case)):
        if row.merged_into in affected or affected.intersection(row.separate_from or []):
            raise ValueError("Linked demo case. Migration cancelled.")
    for key in retired | RECHECK:
        case = cohort[key]
        path = dataset_root() / "synthetic_policies/evaluation/attachments" / f"{LEGACY_TARGETS[key]}.pdf"
        documents = db.scalars(select(Document.sha256).where(Document.case_id == case.id)).all()
        receipts = db.scalars(select(Submission.external_id).where(Submission.case_id == case.id)).all()
        job = db.scalar(select(Job.status).where(Job.case_id == case.id, Job.document_version == case.document_version))
        if (case.provider_id != PROVIDER or case.external_id != key or case.member_id != key
                or case.intake_editor_ids != [ACTOR] or receipts != [key] or case.assigned_to
                or case.status != "needs_review" or case.separate_from or case.merged_into
                or case.document_version not in (1, 2) or job != "completed"
                or documents != [sha256(path.read_bytes()).hexdigest()]):
            raise ValueError(f"Unexpected state for {key}. Migration cancelled.")
    remove(db, {cohort[key].id for key in retired})
    added = seed_ai(db)
    for key in sorted(RECHECK):
        case = cohort[key]
        case.document_version += 1
        queue_analysis(db, case)
        audit(db, actor_id=ACTOR, actor_role="system", case_id=case.id, action="analysis",
              outcome="demo_reanalysis", details={"document_version": case.document_version})
    return added + len(RECHECK)


def repair_diagnoses(db):
    """Only migrate original, completed demo intakes. Preserve reviewer changes."""
    from app.workflows.case_intake import correct_intake

    targets = AI_TARGETS.keys() - DIAGNOSIS_GAPS
    cases = db.scalars(select(Case).join(Submission).join(Job).where(
        Submission.provider_id == PROVIDER, Submission.channel == "portal",
        Submission.request_key.in_(targets), Submission.request_key == Case.external_id,
        Case.provider_id == PROVIDER, Case.member_id == Case.external_id,
        Case.document_version == 1, Case.status == "needs_review", Case.merged_into.is_(None),
        Job.document_version == 1, Job.status == "completed",
        ~select(Decision.id).where(Decision.case_id == Case.id).exists(),
    ).order_by(Case.id).with_for_update(of=Case)).all()
    count = 0
    for case in cases:
        key = case.external_id
        if case.extracted.get("diagnosis_codes") or case.missing_fields != ["diagnosis_codes"]:
            continue
        path = dataset_root() / "synthetic_policies/evaluation/attachments" / f"{AI_TARGETS[key]}.pdf"
        digests = db.scalars(select(Document.sha256).where(Document.case_id == case.id)).all()
        if digests != [sha256(path.read_bytes()).hexdigest()] or case.intake_editor_ids != [ACTOR]:
            raise ValueError(f"Unexpected original submission for {key}. Repair cancelled.")
        correct_intake(db, case_id=case.id, actor_id=ACTOR,
                       corrections={"diagnosis_codes": diagnosis_codes(key)})
        count += 1
    return count


def status(db):
    rows = db.scalars(select(Case)).all()
    states = {row.external_id: row for row in rows if row.provider_id == PROVIDER}
    print(f"Local cases: {len(rows)}. Only the four scripted scenarios below use reference labels.")
    jobs = db.execute(select(Job.status, func.count()).join(Case, Case.id == Job.case_id)
                      .join(Submission, Submission.case_id == Job.case_id)
                      .where(Submission.provider_id == PROVIDER,
                             ((Submission.channel == "portal") & Submission.request_key.in_(AI_TARGETS.keys()))
                             | Case.external_id.in_([f"demo-front-{n}" for n in FRONT]),
                             Job.document_version == Case.document_version)
                      .group_by(Job.status)).all()
    if jobs:
        print("AI demo current jobs:", dict(jobs))
    for ref, (_, description) in SCENARIOS.items():
        if ref == "MRI-1045" and not nurse_can_approve(db):
            description = "Nurse: verify citations. Physician: approve (older API)."
        row = states.get(ref)
        print(f"{row.case_number if row else 'unseeded'}  {row.status if row else 'absent':23} {description}")
    for number in FRONT:
        row = states.get(f"demo-front-{number}")
        if row:
            print(f"{row.case_number}  {row.status:23} {row.service_code or 'processing'}")
    if not find_spec("app.services.cases.policy_change"):
        print("This API image does not support policy change alerts or re-analysis.")
    elif not editions(db)[1]:
        print("No retired v1 edition. The policy comparison case uses the published policy.")


if __name__ == "__main__":
    if (not demo_accounts_enabled() or engine.dialect.name != "postgresql"
            or engine.url.host != "db" or engine.url.database != "policylens"):
        sys.exit("Expected the local PolicyLens demo database.")
    action, *args = sys.argv[1:]
    try:
        with SessionLocal.begin() as db:
            if action in {"status", "snapshot"}:
                db.execute(text("SET TRANSACTION READ ONLY"))
            if action == "snapshot":
                if args:
                    print(snapshot(db, int(args[0])))
                else:
                    count = db.scalar(text("SELECT count(*) FROM cases"))
                    print(f"{count}:{snapshot(db, count, library=True)}")
            else:
                if action in {"seed-all", "reset-all"}:
                    pdf = Path(__file__).resolve().parents[1] / "dataset/synthetic_policies/Training-MRI.pdf"
                    apply_all(db, action.removesuffix("-all"), pdf.read_bytes(),
                              int(args[0]) if args else None, args[1] if len(args) > 1 else None)
                elif action == "rebalance":
                    added = rebalance(db, int(args[0]), args[1])
                    db.flush()
                elif action == "repair-diagnoses":
                    added = repair_diagnoses(db)
                    db.flush()
                elif action in {"demo", "demo-migrate"}:
                    if action == "demo-migrate":
                        migrate_front(db, int(args[0]), args[1])
                    added = prepare_demo(db, showcase=True)
                    db.flush()
                elif action != "status":
                    apply(db, action, int(args[0]) if args else None, args[1] if len(args) > 1 else None)
                status(db)
        if action in {"demo", "demo-migrate", "repair-diagnoses", "rebalance"}:
            print(f"Queued {added} analysis jobs. Check make demo-status.", flush=True)
        if action in {"demo", "demo-migrate"}:
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                with SessionLocal.begin() as db:
                    if finish_front(db):
                        break
                time.sleep(2)
            else:
                sys.exit("First page still processing. Check worker and rerun make demo.")
    except ValueError as error:
        sys.exit(str(error))

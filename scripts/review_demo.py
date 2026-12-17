"""Local synthetic review scenarios. Run via the demo targets in the Makefile."""

from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
import json
import os
from pathlib import Path
import sys

from pypdf import PdfReader
from sqlalchemy import delete, select, text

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


def seed(db, existing):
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


def apply(db, action, count=None, stamp=None, *, library=False):
    if not demo_accounts_enabled():
        raise ValueError("This command requires local demo accounts.")
    if action not in {"seed", "reset", "replace"}:
        raise ValueError("Unknown demo action.")
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        if library:
            db.execute(text("LOCK TABLE policy_versions, policy_chunks IN SHARE ROW EXCLUSIVE MODE"))
        db.execute(text(f"LOCK TABLE {', '.join(TABLES)} IN SHARE ROW EXCLUSIVE MODE"))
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
        for case in rows:
            links = set(case.separate_from or [])
            if case.merged_into:
                links.add(case.merged_into)
            if (links - ids if case.id in ids else links & ids):
                raise ValueError("A demo case is linked to a non-demo case. Reset cancelled.")
        remove(db, ids)
        managed.clear()
    seed(db, managed)


def apply_all(db, action, data, count=None, stamp=None):
    """Let the caller commit the two exercises together or roll back both."""
    import policy_demo

    if action == "reset":
        apply(db, "replace", count, stamp, library=True)
    else:
        policy_demo.apply(db, action, data)
        apply(db, action)
        policy_demo.status(db)


def status(db):
    rows = db.scalars(select(Case)).all()
    states = {row.external_id: row for row in rows if row.provider_id == PROVIDER}
    print(f"Local cases: {len(rows)}. Demo recommendations use synthetic reference labels.")
    for ref, (_, description) in SCENARIOS.items():
        if ref == "MRI-1045" and not nurse_can_approve(db):
            description = "Nurse: verify citations. Physician: approve (older API)."
        row = states.get(ref)
        print(f"{row.case_number if row else 'unseeded'}  {row.status if row else 'absent':23} {description}")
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
                elif action != "status":
                    apply(db, action, int(args[0]) if args else None, args[1] if len(args) > 1 else None)
                status(db)
    except ValueError as error:
        sys.exit(str(error))

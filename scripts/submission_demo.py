"""Submit synthetic documents through the standard intake workflows."""

import argparse
from base64 import b64encode
from datetime import date, timedelta
import os

from sqlalchemy import select, text

import review_demo as demo
from app.cli.policy_seed import seed_policies
from app.core.time import utc
from app.database.models import Case, HistoricalDecision, Patient, PolicyVersion
from app.database.models.cases import CaseNumberCounter
from app.database.session import SessionLocal, engine
from app.privacy import dataset_root
from app.services.audit import audit
from app.workflows.case_intake import intake_json

MRI_NOTES = {"MRI-1042": "CASE-SYN-001-E.pdf", "MRI-1043": "CASE-SYN-001-A.pdf"}
FRONT = range(1046, 1051)

# Birth date, gender, prior service, outcome and reason. All profiles are synthetic.
PROFILES = {
    "demo-front-1046": ("1951-04-16", "Female", 2, "approved", "The opposite eye met the visual impairment criteria."),
    "demo-front-1047": ("1958-08-21", "Male", 10, "partial", "Six initial knee therapy visits were authorized."),
    "demo-front-1048": ("1955-11-03", "Female", 7, "denied", "The prior episode lacked a qualifying oxygen study."),
    "demo-front-1049": ("1988-02-13", "Male", 8, "approved", "A seating evaluation supported the original chair."),
    "demo-front-1050": ("1965-09-07", "Female", 9, "approved", "The previous ulcer had serial wound measurements."),
    "demo-ai-001-B": ("1979-01-17", "Male", 10, "approved", "A prior back pain episode had a therapy plan."),
    "demo-ai-001-D": ("1969-06-09", "Female", 1, "denied", "The earlier episode lacked documented therapy duration."),
    "demo-ai-003-C": ("1959-05-13", "Female", 10, "approved", "Knee rehabilitation goals were documented."),
    "demo-ai-004-A": ("1972-10-14", "Male", 1, "approved", "Prior imaging criteria were met after therapy."),
    "demo-ai-004-B": ("1985-12-02", "Female", 10, "partial", "Four of eight back therapy visits were supported."),
    "demo-ai-005-A": ("1967-07-05", "Male", 5, "approved", "The previous cycle documented functional benefit."),
    "demo-ai-005-B": ("1981-03-26", "Female", 5, "denied", "The earlier request lacked a functional evaluation."),
    "demo-ai-006-A": ("1974-09-18", "Male", 14, "approved", "Sleep symptoms supported diagnostic testing."),
    "demo-ai-008-A": ("1991-06-14", "Female", 10, "approved", "Mobility training goals were documented."),
    "demo-ai-010-A": ("1987-11-23", "Male", 10, "partial", "Six of twelve prior visits had measurable goals."),
    "demo-ai-011-A": ("1976-02-27", "Female", 10, "approved", "A shoulder rehabilitation plan supported treatment."),
}


def submit_mri(db):
    demo.seed_patient_history(db, MRI_NOTES)
    attachments = dataset_root() / "synthetic_policies/evaluation/attachments"
    for ref, filename in MRI_NOTES.items():
        high_cost = ref == "MRI-1043"
        case = intake_json(db, provider_id=demo.PROVIDER, actor_id=demo.ACTOR, payload={
            "submission_id": ref, "external_id": ref, "member_id": demo.member_id(ref),
            "service_code": "SYN-SVC-001", "plan_id": "DEMO-HEALTH", "policy_id": "SYN-001",
            "diagnosis_codes": [demo.DEMO_DIAGNOSES["001"]],
            "urgency": "standard" if high_cost else "expedited",
            "estimated_cost": int(os.getenv("POLICYLENS_HIGH_COST_THRESHOLD", "10000")) if high_cost else 1500,
            "documents": [{"filename": "clinical-note.pdf",
                           "content_base64": b64encode((attachments / filename).read_bytes()).decode()}],
        })
        if case.number != int(ref.removeprefix("MRI-")):
            raise ValueError("Unexpected MRI intake number.")


def seed_submission(db):
    demo.lock_demo(db, True)
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("LOCK TABLE patients, historical_decisions IN SHARE ROW EXCLUSIVE MODE"))
    for model in (Case, CaseNumberCounter, Patient, HistoricalDecision):
        if db.scalar(select(model.id).limit(1)) is not None:
            raise ValueError("Use a fresh submission database. Existing data detected.")
    if db.scalar(select(PolicyVersion.id).limit(1)) is not None:
        raise ValueError("Submission setup requires an empty policy library.")
    seed_policies(db, dataset_root())
    db.flush()
    published = {p.get("policy_id") for p in db.scalars(select(PolicyVersion.definition).where(
        PolicyVersion.status == "published",
    )) if p.get("plan_id") == "DEMO-HEALTH" and p.get("source") == "synthetic"}
    if published != {f"SYN-{n:03}" for n in range(1, 21)}:
        raise ValueError("Expected synthetic policies SYN-001 through SYN-020.")

    submit_mri(db)
    counter = db.get(CaseNumberCounter, 1)
    counter.last_number = 1045
    db.flush()
    demo.seed_front(db, FRONT)
    # Reserve the old 1051 reference for the excluded injection example.
    counter.last_number = 1051
    db.flush()
    demo.seed_ai(db, skip=demo.AI_TARGETS.keys() - PROFILES.keys())
    rows = db.scalars(select(Case).where(Case.external_id.in_(PROFILES))).all()
    if len(rows) != len(PROFILES):
        raise ValueError("Incomplete submission cohort.")
    for case in rows:
        birth, gender, service, outcome, reason = PROFILES[case.external_id]
        if case.number in FRONT and demo.FRONT[case.number][0] == "fax":
            # Link the same synthetic ID printed on the fax before the worker runs.
            case.member_id = f"SYN-MEMBER-{case.number}"
        member = case.member_id
        db.add(Patient(id=member, first_name="Synthetic", last_name=f"Example{case.number}",
                       birth_date=date.fromisoformat(birth), gender=gender))
        db.flush()
        code = f"SYN-SVC-{service:03}"
        db.add(HistoricalDecision(
            id=f"prior-{case.number}", patient_id=member, service_code=code,
            service_name=demo.SERVICES[code], decision=outcome, reason=reason,
            decision_date=utc(case.received_at) - timedelta(days=90 + (case.number * 37) % 300),
        ))
    audit(db, actor_id=demo.ACTOR, actor_role="system", action="demo_patient_seed",
          outcome="synthetic", details={"profiles": len(rows), "historical_decisions": len(rows)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--empty-submission-db", required=True, action="store_true")
    parser.parse_args()
    if (engine.dialect.name, engine.url.host, engine.url.database) != ("postgresql", "db", "policylens"):
        parser.error("Expected the submission Compose PostgreSQL service.")
    try:
        with SessionLocal.begin() as session:
            seed_submission(session)
    except ValueError as error:
        parser.error(str(error))
    print("Synthetic requests submitted for analysis. Check the review queue for progress.")

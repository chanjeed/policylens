"""Prepare a local policy administration exercise without touching review policies."""

import sys

from sqlalchemy import delete, select, text

from app.database.models import Analysis, Audit, Case, Job, PolicyChunk, PolicyVersion
from app.database.session import SessionLocal, engine
from app.libs.ocr import read_pdf
from app.services.audit import audit
from app.services.auth import demo_accounts_enabled
from app.services.policies.library import Definition


TRAINING = Definition(
    source="synthetic", plan_id="TRAINING", policy_id="TR-MRI", version="1",
    effective_date="2026-12-12", title="Lumbar MRI", service_type="imaging",
    service_codes=["TR-SVC-001"],
    scope="This policy applies only to outpatient lumbar MRI requests under the TRAINING plan.",
    limitations="It excludes emergency imaging and studies of other spinal regions.",
    criteria=[
        {"id": "TR-01", "page": 1, "required_documents": ["Request note"],
         "text": "The request note must identify the lumbar MRI and the reason for the examination."},
        {"id": "TR-02", "page": 1, "required_documents": ["Supporting report"],
         "text": "The supporting report must identify the examination date."},
    ],
)
ACTOR = "policy-demo"


def training_draft(data):
    pages = [page.text for page in read_pdf(data)]
    definition = TRAINING.checked(pages)
    for rule in TRAINING.criteria:
        if rule.text not in " ".join(pages[rule.page - 1].split()):
            raise ValueError("Training PDF and criteria differ. Check the source before seeding.")
    return PolicyVersion(filename="Training-MRI.pdf", data=data, pages=pages,
                         definition=definition, status="draft")


def managed_editions(db):
    markers = select(Audit.details["policy_version_id"].as_string()).where(
        Audit.actor_id == ACTOR, Audit.action == "policy_demo_seed", Audit.actor_role == "system",
    )
    return list(db.scalars(select(PolicyVersion).where(PolicyVersion.id.in_(markers))))


def managed_policy(db):
    owned = managed_editions(db)
    if len(owned) > 1:
        raise ValueError("Multiple managed training editions found. Check the library.")
    row = owned[0] if owned else None
    for other in db.scalars(select(PolicyVersion)):
        if other is row:
            continue
        d = other.definition
        key = f"{d.get('plan_id')}:{d.get('policy_id')}:{d.get('version')}".upper()
        if (key == TRAINING.version_key or other.version_key == TRAINING.version_key
                or other.effective_key == TRAINING.effective_key):
            raise ValueError("An unmanaged version conflicts with TRAINING / TR-MRI. No changes made.")
    return row


def remove_training(db, row):
    if row.status not in {"draft", "published", "retired"}:
        raise ValueError("Wait for policy processing to finish.")
    if row.version_key and row.version_key != TRAINING.version_key:
        raise ValueError("This version was published under a different identity. Reset cancelled.")
    linked = db.scalar(select(Analysis.id).where(
        Analysis.result["policy"]["path"].as_string() == f"library/{row.id}",
    ).limit(1))
    if linked:
        raise ValueError("A case references this edition. Reset cancelled.")
    active = db.scalar(select(Job.id).join(Case, Job.case_id == Case.id).where(
        Case.plan_id == TRAINING.plan_id, Job.status.in_(("queued", "running")),
    ).limit(1))
    if active:
        raise ValueError("Wait for training case analysis to finish.")
    remove_edition(db, row)


def remove_edition(db, row):
    db.execute(delete(PolicyChunk).where(PolicyChunk.edition == row.id))
    audit(db, actor_id=ACTOR, actor_role="system", action="policy_demo_reset",
          outcome="removed", details={"policy_version_id": row.id})
    db.delete(row)
    db.flush()


def reset_library(db):
    """Called only after locking and verifying the combined case and policy backup."""
    from app.privacy import dataset_root
    from app.cli.policy_seed import initial_policies

    rows = list(db.scalars(select(PolicyVersion)))
    if any(row.status in {"pending", "extracting"} for row in rows):
        raise ValueError("Wait for policy extraction to finish before resetting the demo.")
    wanted = {f"SYN-{i:03}" for i in range(1, 12)}
    references = {fields["policy_id"]: (path, Definition.model_validate(fields))
                  for path, fields in initial_policies(dataset_root())
                  if fields["policy_id"] in wanted and fields["source"] == "synthetic"}
    keep = {}
    for row in rows:
        d = row.definition
        code = d.get("policy_id")
        if (row.status != "published" or code not in wanted or d.get("source") != "synthetic"
                or d.get("plan_id") != "DEMO-HEALTH"):
            continue
        if code in keep or code not in references:
            raise ValueError(f"Missing reference or ambiguous published policy: {code}. Reset cancelled.")
        path, reference = references[code]
        actual = Definition.model_validate(d)
        if (row.error_code or row.data != path.read_bytes() or actual.service_codes != reference.service_codes
                or actual.criteria != reference.criteria):
            raise ValueError(f"Published policy {code} differs from the demo reference. Reset cancelled.")
        actual.checked(row.pages)
        keep[code] = row.id
    missing = sorted(wanted - keep.keys())
    if missing:
        raise ValueError("Reset cancelled. Missing published policies: " + ", ".join(missing))
    retained = set(keep.values())
    for row in rows:
        if row.id not in retained:
            remove_edition(db, row)
    print(f"Retained {len(retained)} published policies (SYN-001 through SYN-011).")


def apply(db, action, data):
    if not demo_accounts_enabled() or action not in {"seed", "reset"}:
        raise ValueError("Expected a local demo seed or reset.")
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        db.execute(text("LOCK TABLE policy_versions IN SHARE ROW EXCLUSIVE MODE"))
        if action == "reset":
            db.execute(text("LOCK TABLE analyses, jobs, policy_chunks IN SHARE ROW EXCLUSIVE MODE"))
    row = managed_policy(db)
    if row and action == "seed":
        return
    draft = training_draft(data)
    if row:
        remove_training(db, row)
    db.add(draft)
    db.flush()
    audit(db, actor_id=ACTOR, actor_role="system", action="policy_demo_seed",
          outcome="draft", details={"policy_version_id": draft.id, "revision": draft.revision})


def status(db):
    rows = list(db.scalars(select(PolicyVersion)))
    print(f"Local policy editions: {len(rows)}")
    for row in rows:
        d = row.definition
        if (d.get("plan_id"), d.get("policy_id")) == ("DEMO-HEALTH", "SYN-001") and row.status in {"published", "retired"}:
            print(f"Review cases   SYN-001   v{d['version']}   {row.status}")
    row = managed_policy(db)
    if row:
        print(f"System Admin   {row.definition.get('policy_id')}   v{row.definition.get('version')}   {row.status}")
    else:
        print("Training draft absent. Run make demo-policy-seed.")


if __name__ == "__main__":
    if (not demo_accounts_enabled() or engine.dialect.name != "postgresql"
            or engine.url.host != "db" or engine.url.database != "policylens"):
        sys.exit("Expected the local PolicyLens demo database.")
    try:
        with SessionLocal.begin() as db:
            if sys.argv[1] == "status":
                db.execute(text("SET TRANSACTION READ ONLY"))
            else:
                apply(db, sys.argv[1], sys.stdin.buffer.read())
            status(db)
    except ValueError as error:
        sys.exit(str(error))

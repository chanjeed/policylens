"""Migrate the existing demo catalog and stage local Medicare PDFs for human review."""

import argparse
from dataclasses import asdict
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy.orm import Session

from app.integrations.cms import cms_policies
from app.database.session import SessionLocal
from app.database.models import PolicyVersion
from app.libs.ocr import read_pdf
from app.services.policies.library import Definition
from app.services.policies.search import load_policies
from app.privacy import dataset_root
from app.services.audit import audit


DEMO_IDS = {f"SYN-{i:03}" for i in range(1, 21)}


def initial_policies(root: Path):
    for policy in load_policies(root):
        fields = asdict(policy)
        path = root / "synthetic_policies" / fields.pop("path")
        fields.pop("record_id")
        fields["policy_id"] = fields.pop("id")
        yield path, fields
    yield from cms_policies(root)


def seed_policies(db: Session, root: Path) -> int:
    count = 0
    for path, fields in initial_policies(root):
        definition = Definition.model_validate(fields)
        # Stable IDs survive edits to the proposed metadata and retirement.
        row_id = str(uuid5(NAMESPACE_URL, f"policylens/fixture/{definition.version_key}"))
        if db.get(PolicyVersion, row_id) is not None:
            continue
        data = path.read_bytes()
        pages = [page.text for page in read_pdf(data)]
        row = PolicyVersion(id=row_id, filename=path.name, data=data, pages=pages,
                            definition=definition.checked(pages), status="draft")
        # Preserve only the 20 demo editions already used by case analysis.
        if (
            definition.source == "synthetic" and definition.plan_id == "DEMO-HEALTH"
            and definition.version == "1" and definition.policy_id in DEMO_IDS
        ):
            row.status = "published"
            row.version_key = definition.version_key
            row.effective_key = definition.effective_key
        db.add(row)
        audit(db, actor_id="policy-seed", actor_role="system", action="policy_seed", outcome=row.status,
              details={"policy_version_id": row.id})
        count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import pre-labelled evaluation fixtures into a test DB.")
    parser.add_argument("--fixtures", action="store_true", required=True, help="Publish the synthetic test catalog")
    parser.parse_args()
    with SessionLocal.begin() as session:
        added = seed_policies(session, dataset_root())
    print(f"Added {added} policy editions.")

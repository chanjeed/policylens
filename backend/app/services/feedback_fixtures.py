"""Local, fictional regression examples. Never build labels from clinical records."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.paths import ROOT

DATA = ROOT / "dataset/synthetic_policies"


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Citation(_Record):
    path: str
    page: int = Field(ge=1)
    excerpt: str = Field(min_length=1, max_length=1000)


class Criterion(_Record):
    criterion_id: str
    result: Literal["met", "not_met", "unclear"]
    citation: Citation | None


class Example(_Record):
    case_id: str = Field(pattern=r"^CASE-FB-[0-9]{3,8}$")
    plan_id: str
    service_code: str
    policy_id: str
    policy_version: str
    attachment: str
    expected_recommendation: Literal["approve", "pend_for_review"]
    expected_criteria: list[Criterion] = Field(min_length=1)


def _read_examples(root: Path) -> list[dict]:
    manifest = json.loads((root / "policy_manifest.json").read_text())
    policies = {(p["policy_id"], str(p["version"])): p for p in manifest}
    rows = json.loads((root / "evaluation/feedback_cases.json").read_text())
    if not isinstance(rows, list):
        raise ValueError("Expected a list of synthetic examples")
    seen_ids, seen_content = set(), set()
    examples = []
    for row in rows:
        example = Example.model_validate(row)
        policy = policies.get((example.policy_id, example.policy_version))
        if (not policy or policy["plan_id"] != example.plan_id
                or example.service_code not in policy["service_codes"]
                or [c.criterion_id for c in example.expected_criteria] !=
                   [c["criterion_id"] for c in policy["criteria"]]):
            raise ValueError("Example does not match the packaged policy")
        if (example.attachment != f"evaluation/feedback/{example.case_id}.pdf"
                or example.case_id in seen_ids):
            raise ValueError("Invalid or repeated synthetic example")
        seen_ids.add(example.case_id)
        path = (root / example.attachment).resolve()
        if not path.is_relative_to(root.resolve() / "evaluation/feedback"):
            raise ValueError("Invalid example path")
        pdf = path.read_bytes()
        pages = [page.extract_text() or "" for page in PdfReader(BytesIO(pdf)).pages]
        approve = all(c.result == "met" for c in example.expected_criteria)
        if approve != (example.expected_recommendation == "approve"):
            raise ValueError("Recommendation conflicts with criteria")
        for criterion in example.expected_criteria:
            ref = criterion.citation
            if ref is None and criterion.result == "unclear":
                continue
            if (not ref or ref.path != example.attachment or ref.page > len(pages)
                    or not ref.excerpt.strip() or ref.excerpt not in pages[ref.page - 1]):
                raise ValueError("Invalid feedback citation")
        # Ignore the example identifier when detecting repeated clinical content.
        content = tuple(" ".join(p.replace(example.case_id, "").split()) for p in pages)
        if content in seen_content:
            raise ValueError("Repeated feedback document")
        seen_content.add(content)
        policy_path = (root / policy["path"]).resolve()
        if not policy_path.is_relative_to(root.resolve() / "pdf"):
            raise ValueError("Invalid policy path")
        policy_digest = sha256(policy_path.read_bytes()).hexdigest()
        payload = json.dumps([row, policy, policy_digest, sha256(pdf).hexdigest()], sort_keys=True).encode()
        examples.append({**row, "digest": sha256(payload).hexdigest()})
    return examples


def fixtures() -> list[dict]:
    """Return only checked synthetic material for physician review."""
    try:
        return _read_examples(DATA)
    except (OSError, PyPdfError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("Invalid synthetic feedback catalog") from exc


def approved_labels(db: Session) -> list[dict]:
    """Keep the approved content fixed even after the catalog is edited."""
    from app.database.models import FeedbackCandidate

    accepted = db.execute(select(
        FeedbackCandidate.synthetic_id, FeedbackCandidate.fixture_digest,
    ).where(FeedbackCandidate.status == "accepted").order_by(FeedbackCandidate.synthetic_id)).all()
    if not accepted:
        return []
    catalog = {row["case_id"]: row for row in fixtures()}
    labels = []
    for key, digest in accepted:
        row = catalog.get(key)
        if not row or row["digest"] != digest:
            raise ValueError("An accepted synthetic example has changed or is missing")
        labels.append({name: value for name, value in row.items() if name != "digest"})
    return labels

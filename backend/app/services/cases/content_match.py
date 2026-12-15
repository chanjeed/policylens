"""Provider-scoped intake matching. Never compare free text or send identifiers to a model."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Analysis, Case, Decision, Document, InformationRequest, Submission
from app.privacy import as_date


OPEN = ("received", "analyzing", "needs_review", "ready")


def serialize(db: Session, provider_id: str) -> None:
    # Concurrent submissions can have different request keys and no existing row to lock.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(provider_id))))


def fields(db: Session, case: Case) -> dict:
    result = db.scalar(select(Analysis.result).where(
        Analysis.case_id == case.id, Analysis.document_version == case.document_version,
    ))
    data = {**((result or {}).get("extracted") or {}), **case.extracted}
    values = {key: item.get("value") for key, item in data.items()
              if isinstance(item, dict) and type(item.get("confidence")) in {int, float}
              and item["confidence"] >= 0.82}
    npi = values.get("provider_npi") or values.get("provider_id")
    return {
        "blocked": "document_instruction_blocked" in ((result or {}).get("review_flags") or []),
        "member_id": case.member_id, "service_code": case.service_code,
        "plan_id": case.plan_id, "policy_id": case.policy_id,
        "provider_npi": npi, "service_date": values.get("service_date"),
        "diagnosis_codes": values.get("diagnosis_codes") or [],
        "requested_units": values.get("requested_units"), "encounter_id": values.get("encounter_id"),
        "estimated_cost": case.estimated_cost, "urgency": case.urgency,
    }


def eligible(db: Session, case: Case) -> bool:
    return (case.status in OPEN and not case.merged_into
            and not db.scalar(select(Decision.id).where(Decision.case_id == case.id).limit(1))
            and not db.scalar(select(InformationRequest.id).where(InformationRequest.case_id == case.id).limit(1)))


def _codes(data: dict) -> set[str]:
    return {code.strip().upper().replace(".", "") for code in data["diagnosis_codes"] if code.strip()}


def candidates(db: Session, provider: str, data: dict, hashes: set[str], *,
               source: Case | None = None, lock: bool = False) -> list[tuple[Case, bool]]:
    day = as_date(data.get("service_date"))
    if not day or not data.get("member_id") or not data.get("service_code"):
        return []
    query = select(Case).where(
        Case.provider_id == provider, Case.member_id == data["member_id"],
        Case.status.in_(OPEN), Case.merged_into.is_(None),
    ).order_by(Case.received_at, Case.id)
    if source:
        query = query.where(Case.id != source.id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    matches = []
    for other in db.scalars(query):
        if source and (other.id in (source.separate_from or []) or source.id in (other.separate_from or [])):
            continue
        if (other.service_code or "").upper() != data["service_code"].upper() or not eligible(db, other):
            continue
        prior = fields(db, other)
        if as_date(prior["service_date"]) != day:
            continue
        if any(data.get(k) and prior[k] and data[k] != prior[k]
               for k in ("provider_npi", "plan_id", "policy_id", "encounter_id")):
            continue
        matches.append((other, _can_auto_merge(db, other, prior, data, hashes, source)))
    return matches


def _can_auto_merge(
    db: Session, other: Case, prior: dict, data: dict, hashes: set[str], source: Case | None,
) -> bool:
    """A compatible candidate may still need manual review of identity, cost or units."""
    npi = data.get("provider_npi")
    same_npi = bool(npi and npi == prior["provider_npi"] and len(npi) == 10 and npi.isdigit())
    same_pdf = bool(hashes and db.scalar(select(Document.id).where(
        Document.case_id == other.id, Document.sha256.in_(hashes),
    ).limit(1)))
    codes = _codes(data)
    same_codes = bool(codes and codes == _codes(prior))
    conflict = any(data.get(k) is not None and prior[k] is not None and data[k] != prior[k]
                   for k in ("requested_units", "estimated_cost"))
    # Structured requests can identify the same organization via its account.
    # Never infer an absent NPI from OCR or the FAX receiving account.
    same_account = (source is None and not npi and not prior["provider_npi"]
                    and not db.scalar(select(Submission.id).where(
                        Submission.case_id == other.id, Submission.channel == "fax",
                    ).limit(1)))
    strong = ((same_npi or same_account) and same_codes) or (same_pdf and _codes(prior) == codes)
    return strong and not conflict and not prior["blocked"] and not data.get("blocked")


def automatic_match(matches: list[tuple[Case, bool]]) -> Case | None:
    """Any ambiguity, even a second weak candidate, prevents automatic association."""
    if len(matches) != 1:
        return None
    case, can_auto_merge = matches[0]
    return case if can_auto_merge else None


def existing(db: Session, source: Case, *, lock: bool = False) -> list[tuple[Case, bool]]:
    if not eligible(db, source):
        return []
    hashes = set(db.scalars(select(Document.sha256).where(Document.case_id == source.id)))
    return candidates(db, source.provider_id, fields(db, source), hashes, source=source, lock=lock)

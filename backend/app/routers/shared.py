"""Shared case access checks, identifier parsing, and bounded uploads."""

from enum import IntEnum
from uuid import UUID

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.dependencies.access import deny
from app.services.auth import Principal
from app.services.documents.validation import MAX_DOCUMENT_BYTES
from app.database.models import Case


class PageSize(IntEnum):
    TEN = 10
    TWENTY_FIVE = 25
    FIFTY = 50


def parse_identifier(value: str) -> str | None:
    try:
        return str(UUID(value))
    except ValueError:
        return None


def require_case(db: Session, principal: Principal, case_id: str, action: str) -> Case:
    if principal.role == "systemadmin":
        deny(db, principal, action, "permission_required")
    reference = parse_identifier(case_id)
    item = db.get(Case, reference) if reference else None
    while item and item.merged_into:
        item = db.get(Case, item.merged_into)
    if item is None or (principal.role == "provider" and item.provider_id != principal.provider_id):
        deny(db, principal, action, "case_not_found", status=404, case_id=reference)
    return item


def require_capability(db: Session, principal: Principal, role: str, action: str, case_id: str | None = None) -> None:
    if not principal.permits(role):
        deny(db, principal, action, "permission_required", case_id=case_id)


def upload_bytes(file: UploadFile) -> bytes:
    return file.file.read(MAX_DOCUMENT_BYTES + 1)

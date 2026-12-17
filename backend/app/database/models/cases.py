"""Case intake, attached documents and information requests."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, LargeBinary,
    String, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.models.common import new_id, now
from app.database.session import Base


class CaseNumberCounter(Base):
    __tablename__ = "case_number_counter"
    __table_args__ = (CheckConstraint("id = 1", name="single_case_counter"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    last_number: Mapped[int] = mapped_column(Integer)


def next_case_number(context) -> int:
    # The row lock lasts until this case commits. A rollback returns the number.
    return context.connection.scalar(text("""
        INSERT INTO case_number_counter (id, last_number) VALUES (1, 1042)
        ON CONFLICT (id) DO UPDATE SET last_number = case_number_counter.last_number + 1
        RETURNING last_number
    """))


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        UniqueConstraint("provider_id", "external_id", name="unique_case_reference"),
        CheckConstraint("number BETWEEN 1 AND 9999999", name="case_number_range"),
        Index("unique_case_number", "number", unique=True),
        Index("ix_cases_status_deadline", "status", "deadline_at"),
        Index("ix_cases_match", "provider_id", "member_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    number: Mapped[int] = mapped_column(Integer, default=next_case_number)
    provider_id: Mapped[str] = mapped_column(String(128), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(128))
    merged_into: Mapped[str | None] = mapped_column(String(36))
    assigned_to: Mapped[str | None] = mapped_column(String(64))
    separate_from: Mapped[list[str] | None] = mapped_column(JSON)
    member_id: Mapped[str | None] = mapped_column(String(128))
    service_code: Mapped[str | None] = mapped_column(String(64))
    plan_id: Mapped[str | None] = mapped_column(String(96))
    policy_id: Mapped[str | None] = mapped_column(String(96))
    estimated_cost: Mapped[int | None] = mapped_column(Integer)
    urgency: Mapped[str] = mapped_column(String(16), default="standard")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="received")
    document_version: Mapped[int] = mapped_column(Integer, default=1)
    intake_editor_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    extracted: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    missing_fields: Mapped[list[str]] = mapped_column(JSON, default=list)

    @property
    def case_number(self) -> str:
        return f"PA-{self.number:07d}"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("case_id", "sha256", name="unique_document_digest"),
        Index("ix_documents_case_version", "case_id", "version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(180))
    kind: Mapped[str] = mapped_column(String(24), default="attachment")
    data: Mapped[bytes] = mapped_column(LargeBinary)
    sha256: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class InformationRequest(Base):
    """One editable draft and its eventual exchange per reviewed case version."""

    __tablename__ = "information_requests"
    __table_args__ = (
        UniqueConstraint("case_id", "document_version", name="unique_request_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id"))
    document_version: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    clinical: Mapped[bool] = mapped_column(Boolean, default=False)
    message: Mapped[str] = mapped_column(Text)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    requires_pdf: Mapped[bool] = mapped_column(Boolean)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_by: Mapped[str | None] = mapped_column(String(128))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response: Mapped[str | None] = mapped_column(Text)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id"))
    __mapper_args__ = {"version_id_col": revision}


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("provider_id", "channel", "request_key", name="unique_submission_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id"), index=True)
    provider_id: Mapped[str] = mapped_column(String(128))
    channel: Mapped[str] = mapped_column(String(24))
    request_key: Mapped[str] = mapped_column(String(128))
    request_digest: Mapped[str] = mapped_column(String(64))
    external_id: Mapped[str | None] = mapped_column(String(128))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

"""Policy versions and their indexed chunks."""

from datetime import datetime
import json
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from app.database.models.common import new_id, now
from app.database.session import Base


class PolicyVersion(Base):
    """One PDF and its reviewed rules. Published content stays immutable."""

    __tablename__ = "policy_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    filename: Mapped[str] = mapped_column(String(180))
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    pages: Mapped[list[str]] = mapped_column(JSON, default=list, deferred=True)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    error_code: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Reserve a version forever, and a start date only while published.
    version_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    effective_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": revision}
    index_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    index_error: Mapped[bool | None] = mapped_column(Boolean)


class Vector(UserDefinedType):
    """Native pgvector storage. SQLite tests store the same values as JSON."""

    cache_ok = True

    def get_col_spec(self, **kwargs):
        return "vector"

    def bind_processor(self, dialect):
        return lambda values: json.dumps(values, allow_nan=False)


class PolicyChunk(Base):
    __tablename__ = "policy_chunks"

    edition: Mapped[str] = mapped_column(ForeignKey("policy_versions.id"), primary_key=True)
    profile: Mapped[str] = mapped_column(String(128), primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    page: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(JSON().with_variant(Vector(), "postgresql"))

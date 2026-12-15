"""Synthetic evaluation history and physician-reviewed feedback candidates."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class QualityRun(Base):
    __tablename__ = "quality_runs"

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    summary: Mapped[dict] = mapped_column(JSON)
    baseline_id: Mapped[str | None] = mapped_column(ForeignKey("quality_runs.run_id"))
    comparison: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class FeedbackCandidate(Base):
    __tablename__ = "feedback_candidates"

    decision_id: Mapped[str] = mapped_column(ForeignKey("decisions.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    synthetic_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    fixture_digest: Mapped[str | None] = mapped_column(String(64))

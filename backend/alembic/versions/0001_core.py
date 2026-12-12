"""Create the case workflow, queue, decisions and audit schema."""

from alembic import op
import sqlalchemy as sa


revision = "0001_core"
down_revision = None
branch_labels = None
depends_on = None


def _id():
    return sa.Column("id", sa.String(36), primary_key=True)


def _case_id():
    return sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id"), nullable=False)


def _created_at():
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "cases", _id(),
        sa.Column("provider_id", sa.String(128), nullable=False),
        sa.Column("external_id", sa.String(128)),
        sa.Column("member_id", sa.String(128)),
        sa.Column("service_code", sa.String(64)),
        sa.Column("plan_id", sa.String(96)),
        sa.Column("policy_id", sa.String(96)),
        sa.Column("estimated_cost", sa.Integer),
        sa.Column("urgency", sa.String(16), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("document_version", sa.Integer, nullable=False),
        sa.Column("intake_editor_ids", sa.JSON, nullable=False),
        sa.Column("extracted", sa.JSON, nullable=False),
        sa.Column("missing_fields", sa.JSON, nullable=False),
        sa.UniqueConstraint("provider_id", "external_id", name="unique_case_reference"),
    )
    op.create_index("ix_cases_status_deadline", "cases", ["status", "deadline_at"])
    op.create_table(
        "documents", _id(), _case_id(),
        sa.Column("filename", sa.String(180), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("data", sa.LargeBinary, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        _created_at(),
        sa.UniqueConstraint("case_id", "sha256", name="unique_document_digest"),
    )
    op.create_index("ix_documents_case_version", "documents", ["case_id", "version"])
    op.create_table(
        "submissions", _id(), _case_id(),
        sa.Column("provider_id", sa.String(128), nullable=False),
        sa.Column("channel", sa.String(24), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider_id", "channel", "request_key", name="unique_submission_key"),
    )
    op.create_index("ix_submissions_case_id", "submissions", ["case_id"])
    op.create_table(
        "jobs", _id(), _case_id(),
        sa.Column("document_version", sa.Integer, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("lease_token", sa.String(36)),
        sa.Column("error_code", sa.String(64)),
        _created_at(), sa.UniqueConstraint("case_id", "document_version", name="unique_analysis_job"),
    )
    op.create_index("ix_jobs_status_available", "jobs", ["status", "available_at"])
    op.create_table(
        "analyses", _id(), _case_id(),
        sa.Column("document_version", sa.Integer, nullable=False), sa.Column("result", sa.JSON, nullable=False),
        _created_at(), sa.UniqueConstraint("case_id", "document_version", name="unique_analysis_version"),
    )
    op.create_table(
        "decisions", _id(), _case_id(),
        sa.Column("reviewer_id", sa.String(128), nullable=False),
        sa.Column("reviewer_role", sa.String(32), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False), sa.Column("reason", sa.Text),
        sa.Column("document_version", sa.Integer, nullable=False),
        sa.Column("confirmed", sa.Boolean, nullable=False), _created_at(),
        sa.UniqueConstraint("case_id", "document_version", "reviewer_id", name="unique_reviewer_decision"),
    )
    op.create_table(
        "audit_events", _id(),
        sa.Column("actor_id", sa.String(128), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("case_id", sa.String(36)),
        sa.Column("outcome", sa.String(40), nullable=False),
        sa.Column("details", sa.JSON, nullable=False), _created_at(),
    )
    op.create_index("ix_audit_case_created", "audit_events", ["case_id", "created_at"])


def downgrade() -> None:
    for name in ("audit_events", "decisions", "analyses", "jobs", "submissions", "documents", "cases"):
        op.drop_table(name)

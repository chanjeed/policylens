"""Keep each case's requests and responses with the reviewed document version."""

from alembic import op
import sqlalchemy as sa


revision = "0004_information_requests"
down_revision = "0003_policy_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "information_requests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id"), nullable=False),
        sa.Column("document_version", sa.Integer, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("requires_pdf", sa.Boolean, nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("sent_by", sa.String(128)),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.Column("response", sa.Text),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id")),
        sa.UniqueConstraint("case_id", "document_version", name="unique_request_version"),
    )


def downgrade() -> None:
    op.drop_table("information_requests")

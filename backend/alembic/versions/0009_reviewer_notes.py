"""Store masked, case-level notes from clinical reviewers."""

from alembic import op
import sqlalchemy as sa


revision = "0009_reviewer_notes"
down_revision = "0008_content_match"


def upgrade() -> None:
    op.create_table(
        "reviewer_notes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id"), nullable=False),
        sa.Column("account", sa.String(128), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_reviewer_notes_case_created", "reviewer_notes", ["case_id", "created_at"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM reviewer_notes LIMIT 1")):
        raise RuntimeError("Restore a pre-notes snapshot before removing reviewer note history.")
    op.drop_table("reviewer_notes")

"""Preserve old receipt URLs and intake decisions on possible duplicates."""

from alembic import op
import sqlalchemy as sa


revision = "0008_content_match"
down_revision = "0007_clinical_drafts"


def upgrade() -> None:
    op.add_column("submissions", sa.Column("external_id", sa.String(128)))
    op.add_column("cases", sa.Column("merged_into", sa.String(36)))
    op.add_column("cases", sa.Column("separate_from", sa.JSON()))
    op.create_index("ix_cases_match", "cases", ["provider_id", "member_id"])


def downgrade() -> None:
    # Dropping aliases would expose duplicate receipts as live cases.
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM cases WHERE merged_into IS NOT NULL OR separate_from IS NOT NULL")):
        raise RuntimeError("Restore a pre-merge snapshot before removing duplicate resolution history.")
    op.drop_index("ix_cases_match", table_name="cases")
    op.drop_column("submissions", "external_id")
    op.drop_column("cases", "separate_from")
    op.drop_column("cases", "merged_into")

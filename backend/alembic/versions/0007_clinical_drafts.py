"""Protect clinical drafts. Existing drafts were all created by intake."""

from alembic import op
import sqlalchemy as sa


revision = "0007_clinical_drafts"
down_revision = "0006_merge_local_workflows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("information_requests", sa.Column(
        "clinical", sa.Boolean, nullable=False, server_default=sa.false(),
    ))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text(
        "SELECT 1 FROM information_requests WHERE clinical AND sent_at IS NULL LIMIT 1"
    )):
        raise RuntimeError("Resolve clinical drafts before removing their access controls.")
    op.drop_column("information_requests", "clinical")

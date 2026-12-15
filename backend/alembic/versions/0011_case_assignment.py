"""Track optional reviewer ownership without changing authorization."""

from alembic import op
import sqlalchemy as sa


revision = "0011_case_assignment"
down_revision = "0010_patient_history"


def upgrade() -> None:
    op.add_column("cases", sa.Column("assigned_to", sa.String(64), nullable=True))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM cases WHERE assigned_to IS NOT NULL LIMIT 1")):
        raise RuntimeError("Preserve active assignments before removing the assignment column.")
    op.drop_column("cases", "assigned_to")

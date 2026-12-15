"""Add the patient directory and historical decisions without changing live cases."""

from alembic import op
import sqlalchemy as sa


revision = "0010_patient_history"
down_revision = "0009_reviewer_notes"


def upgrade() -> None:
    op.create_table(
        "patients",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("first_name", sa.String(128), nullable=False),
        sa.Column("last_name", sa.String(128), nullable=False),
        sa.Column("birth_date", sa.Date, nullable=False),
        sa.Column("gender", sa.String(32), nullable=False),
    )
    op.create_table(
        "historical_decisions",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("patient_id", sa.String(128), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("service_code", sa.String(64), nullable=False),
        sa.Column("service_name", sa.String(256), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("decision_date", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_historical_decisions_patient_date", "historical_decisions",
                    ["patient_id", "decision_date"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM patients LIMIT 1")):
        raise RuntimeError("Restore a pre-import snapshot before removing patient history.")
    op.drop_table("historical_decisions")
    op.drop_table("patients")

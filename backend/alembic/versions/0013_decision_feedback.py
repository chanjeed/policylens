"""Preserve the AI recommendation available at each new signature."""

from alembic import op
import sqlalchemy as sa


revision = "0013_decision_feedback"
down_revision = "0012_quality_runs"


def upgrade() -> None:
    with op.batch_alter_table("decisions") as batch:
        batch.add_column(sa.Column("feedback_code", sa.String(32)))
        batch.add_column(sa.Column("signed_recommendation", sa.String(32)))
        batch.add_column(sa.Column("analysis_id", sa.String(36)))
        batch.create_foreign_key("fk_decision_analysis", "analyses", ["analysis_id"], ["id"])

    op.create_table(
        "feedback_candidates",
        sa.Column("decision_id", sa.String(36), sa.ForeignKey("decisions.id"), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("synthetic_id", sa.String(64), unique=True),
        sa.Column("fixture_digest", sa.String(64)),
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text(
        "SELECT 1 FROM decisions WHERE signed_recommendation IS NOT NULL OR feedback_code IS NOT NULL "
        "OR analysis_id IS NOT NULL LIMIT 1"
    )) or op.get_bind().scalar(sa.text("SELECT 1 FROM feedback_candidates LIMIT 1")):
        raise RuntimeError("Preserve signed feedback before removing the feedback schema.")
    op.drop_table("feedback_candidates")
    with op.batch_alter_table("decisions") as batch:
        batch.drop_constraint("fk_decision_analysis", type_="foreignkey")
        batch.drop_column("analysis_id")
        batch.drop_column("signed_recommendation")
        batch.drop_column("feedback_code")

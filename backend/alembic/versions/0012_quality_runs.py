"""Keep only validated synthetic evaluation summaries and comparison results."""

from alembic import op
import sqlalchemy as sa


revision = "0012_quality_runs"
down_revision = "0011_case_assignment"


def upgrade() -> None:
    op.create_table(
        "quality_runs",
        sa.Column("run_id", sa.String(36), primary_key=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("baseline_id", sa.String(36), sa.ForeignKey("quality_runs.run_id")),
        sa.Column("comparison", sa.JSON()),
    )
    op.create_index("ix_quality_runs_evaluated_at", "quality_runs", ["evaluated_at"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM quality_runs LIMIT 1")):
        raise RuntimeError("Preserve evaluation history before removing the quality_runs table.")
    op.drop_table("quality_runs")

"""Track synthetic DeepEval progress and aggregate scores without clinical text."""

from alembic import op
import sqlalchemy as sa


revision = "0016_deepeval_runs"
down_revision = "0015_user_credentials"


def upgrade() -> None:
    op.create_table(
        "deepeval_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("completed", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("criteria", sa.Integer(), nullable=False),
        sa.Column("generator", sa.String(128), nullable=False),
        sa.Column("judge", sa.String(128), nullable=False),
        sa.Column("means", sa.JSON(), nullable=False),
        sa.Column("error", sa.String(128)),
        sa.CheckConstraint("state IN ('running', 'saved', 'failed')", name="ck_deepeval_runs_state"),
    )
    op.create_index("ix_deepeval_runs_started_at", "deepeval_runs", ["started_at"])
    op.create_index(
        "uq_deepeval_runs_running", "deepeval_runs", ["state"], unique=True,
        sqlite_where=sa.text("state = 'running'"), postgresql_where=sa.text("state = 'running'"),
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM deepeval_runs LIMIT 1")):
        raise RuntimeError("Preserve DeepEval history before removing the deepeval_runs table.")
    op.drop_table("deepeval_runs")

"""Keep aggregate criterion score distributions for threshold diagnostics."""

from alembic import op
import sqlalchemy as sa

revision = "0017_deepeval_counts"
down_revision = "0016_deepeval_runs"


def upgrade() -> None:
    op.add_column("deepeval_runs", sa.Column("score_counts", sa.JSON(), nullable=True))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM deepeval_runs WHERE score_counts IS NOT NULL LIMIT 1")):
        raise RuntimeError("Preserve DeepEval score distributions before removing score_counts.")
    op.drop_column("deepeval_runs", "score_counts")

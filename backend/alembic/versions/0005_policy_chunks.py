"""Store an immutable set of passages for each published edition and embedding profile."""

from alembic import op
import sqlalchemy as sa

revision = "0005_policy_chunks"
down_revision = "0003_policy_versions"
branch_labels = None
depends_on = None


class Vector(sa.types.UserDefinedType):
    def get_col_spec(self, **kwargs):
        return "vector"


def upgrade() -> None:
    op.add_column("policy_versions", sa.Column("index_due_at", sa.DateTime(timezone=True)))
    op.add_column("policy_versions", sa.Column("index_error", sa.Boolean()))
    op.create_table(
        "policy_chunks",
        sa.Column("edition", sa.String(36), sa.ForeignKey("policy_versions.id"), primary_key=True),
        sa.Column("profile", sa.String(128), primary_key=True),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("embedding", sa.JSON().with_variant(Vector(), "postgresql"), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("policy_chunks")
    op.drop_column("policy_versions", "index_error")
    op.drop_column("policy_versions", "index_due_at")

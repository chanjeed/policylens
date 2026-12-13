"""Join the local information-request and policy search branches without modifying either."""

revision = "0006_merge_local_workflows"
down_revision = ("0004_information_requests", "0005_policy_chunks")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

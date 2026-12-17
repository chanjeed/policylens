"""Give each authorization a durable PA number independent of its external ID."""

from alembic import op
import sqlalchemy as sa


revision = "0018_case_numbers"
down_revision = "0017_deepeval_counts"


def upgrade() -> None:
    op.create_table(
        "case_number_counter",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("last_number", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1", name="single_case_counter"),
    )
    # SQLite cannot alter nullability without replacing the parent of many FKs.
    # Backfill in place, including cases with existing decisions and documents.
    op.execute("""
        ALTER TABLE cases ADD COLUMN number INTEGER NOT NULL DEFAULT 1042
        CONSTRAINT case_number_range CHECK (number BETWEEN 1 AND 9999999)
    """)
    op.execute("""
        WITH tagged AS (
            SELECT id, received_at,
                CASE WHEN provider_id = 'provider-demo'
                    AND external_id IN ('MRI-1042','MRI-1043','MRI-1044','MRI-1045')
                    AND EXISTS (SELECT 1 FROM audit_events a WHERE a.case_id = cases.id
                                AND a.actor_id = 'review-demo' AND a.action = 'demo_seed')
                    THEN CAST(substr(external_id, 5) AS INTEGER) END AS demo_number
            FROM cases
        ), numbered AS (
            SELECT id, coalesce(demo_number,
                coalesce(max(demo_number) OVER (), 1041)
                + row_number() OVER (PARTITION BY demo_number ORDER BY received_at, id)
            ) AS assigned FROM tagged
        )
        UPDATE cases SET number = (SELECT assigned FROM numbered WHERE numbered.id = cases.id)
    """)
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column("cases", "number", server_default=None)
    op.create_index("unique_case_number", "cases", ["number"], unique=True)
    op.execute("""
        INSERT INTO case_number_counter (id, last_number)
        SELECT 1, max(number) FROM cases HAVING count(*) > 0
    """)


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM case_number_counter LIMIT 1")):
        raise RuntimeError("Preserve issued PA numbers before downgrading.")
    op.drop_index("unique_case_number", table_name="cases")
    op.drop_column("cases", "number")
    op.drop_table("case_number_counter")

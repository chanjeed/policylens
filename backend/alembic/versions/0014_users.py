"""Move the synthetic account directory into the database."""

from alembic import op
import sqlalchemy as sa

revision = "0014_users"
down_revision = "0013_decision_feedback"


def seed_users(connection):
    users = sa.table("users", *(sa.column(name, sa.String) for name in (
        "account", "label", "role", "provider_id",
    )), sa.column("display_order", sa.Integer))
    rows = [
        ("intake", "Intake coordinator", "intake", None),
        ("nurse", "Nurse reviewer", "nurse", None),
        ("physician", "Physician reviewer", "physician", None),
        ("second-physician", "Second physician", "physician", None),
        ("provider", "Provider", "provider", "provider-demo"),
        ("other-provider", "Second provider", "provider", "provider-other"),
        ("systemadmin", "System Admin", "systemadmin", None),
    ]
    connection.execute(users.insert(), [
        dict(account=account, label=label, role=role, provider_id=provider, display_order=index)
        for index, (account, label, role, provider) in enumerate(rows)
    ])


def upgrade():
    op.create_table(
        "users",
        sa.Column("account", sa.String(64), primary_key=True),
        sa.Column("label", sa.String(128), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("provider_id", sa.String(128)),
        sa.Column("display_order", sa.Integer, nullable=False, server_default="100"),
    )
    seed_users(op.get_bind())
    with op.batch_alter_table("api_auth_state") as batch:
        batch.create_foreign_key("fk_auth_user", "users", ["account"], ["account"])


def downgrade():
    with op.batch_alter_table("api_auth_state") as batch:
        batch.drop_constraint("fk_auth_user", type_="foreignkey")
    op.drop_table("users")

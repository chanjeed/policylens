"""Require unique usernames and locked-by-default password credentials."""

from alembic import op
import sqlalchemy as sa

revision = "0015_user_credentials"
down_revision = "0014_users"


def upgrade():
    # Adding columns in place preserves SQLite references from api_auth_state.
    op.add_column("users", sa.Column("username", sa.String(64), nullable=False, server_default=""))
    op.add_column("users", sa.Column("password_hash", sa.String(255), nullable=False, server_default="!"))
    op.execute("UPDATE users SET username = account")
    op.create_index("uq_users_username", "users", ["username"], unique=True)
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column("users", "username", server_default=None)
        op.alter_column("users", "password_hash", server_default=None)
    op.execute("UPDATE api_auth_state SET generation = generation + 1")


def downgrade():
    op.drop_index("uq_users_username", table_name="users")
    op.drop_column("users", "password_hash")
    op.drop_column("users", "username")

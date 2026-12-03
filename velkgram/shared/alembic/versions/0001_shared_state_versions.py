"""shared: state_versions

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE state_versions (
            name text PRIMARY KEY,
            version integer NOT NULL DEFAULT 0
        )
        """
    )
    op.execute("INSERT INTO state_versions (name, version) VALUES ('wishlist', 0), ('channels', 0)")

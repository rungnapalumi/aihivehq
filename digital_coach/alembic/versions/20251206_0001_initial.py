"""initial schema

Revision ID: 20251206_0001
Revises:
Create Date: 2025-12-06
"""

from alembic import op

revision = "20251206_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Schema created via SQLAlchemy metadata in Stage 2 bootstrap; revision anchors migrations.
    pass


def downgrade() -> None:
    pass
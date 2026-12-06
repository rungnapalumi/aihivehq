"""stage 2.6: session memory and spend reservations

Revision ID: 20251206_0002
Revises: 20251206_0001
"""

from alembic import op
import sqlalchemy as sa

revision = "20251206_0002"
down_revision = "20251206_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("coaching_sessions", sa.Column("session_memory_json", sa.JSON()))
    op.create_table(
        "spend_reservations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("coaching_sessions.id"), nullable=False),
        sa.Column("reserved_usd", sa.Float(), nullable=False),
        sa.Column("status", sa.String(32), server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )


def downgrade() -> None:
    op.drop_table("spend_reservations")
    op.drop_column("coaching_sessions", "session_memory_json")
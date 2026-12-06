"""NOT NULL alignment and foreign-key indexes for alembic check.

Revision ID: 20251207_0005
Revises: 20251207_0004
"""

from alembic import op
import sqlalchemy as sa

revision = "20251207_0005"
down_revision = "20251207_0004"
branch_labels = None
depends_on = None


def _set_not_null(table: str, column: str) -> None:
    op.alter_column(table, column, existing_type=sa.Integer(), nullable=False)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    insp = sa.inspect(bind)

    not_null = [
        ("ai_usage_logs", "prompt_tokens"),
        ("ai_usage_logs", "completion_tokens"),
        ("ai_usage_logs", "estimated_cost_usd"),
        ("ai_usage_logs", "created_at"),
        ("analytics_events", "created_at"),
        ("auth_rate_limits", "attempt_count"),
        ("coaching_messages", "credit_deducted"),
        ("coaching_messages", "created_at"),
        ("coaching_sessions", "locale"),
        ("coaching_sessions", "finished_early"),
        ("coaching_sessions", "session_spend_usd"),
        ("coaching_sessions", "created_at"),
        ("coaching_sessions", "updated_at"),
        ("entitlements", "created_at"),
        ("magic_link_tokens", "created_at"),
        ("payment_orders", "currency"),
        ("payment_orders", "source_type"),
        ("payment_orders", "is_test"),
        ("payment_orders", "provider"),
        ("payment_orders", "created_at"),
        ("payment_orders", "updated_at"),
        ("payment_webhook_events", "processed_at"),
        ("spend_budgets", "cumulative_spend_usd"),
        ("spend_budgets", "updated_at"),
        ("spend_reservations", "created_at"),
        ("users", "locale"),
        ("users", "created_at"),
    ]
    tables = set(insp.get_table_names())
    for table, col in not_null:
        if table in tables:
            op.alter_column(table, col, nullable=False)

    indexes = [
        ("ix_ai_usage_logs_session_id", "ai_usage_logs", ["session_id"]),
        ("ix_analytics_events_event_name", "analytics_events", ["event_name"]),
        ("ix_coaching_messages_session_id", "coaching_messages", ["session_id"]),
        ("ix_coaching_sessions_entitlement_id", "coaching_sessions", ["entitlement_id"]),
        ("ix_coaching_sessions_user_id", "coaching_sessions", ["user_id"]),
        ("ix_entitlements_user_id", "entitlements", ["user_id"]),
    ]
    for name, table, cols in indexes:
        if table not in tables:
            continue
        existing = {i["name"] for i in insp.get_indexes(table)}
        if name not in existing:
            op.create_index(name, table, cols, unique=False)


def downgrade() -> None:
    pass
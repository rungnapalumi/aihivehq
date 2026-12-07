"""stage 2 baseline schema

Revision ID: 20251206_0001
Revises:
"""

from alembic import op
import sqlalchemy as sa

revision = "20251206_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("locale", sa.String(8), server_default="en"),
        sa.Column("privacy_consent_at", sa.DateTime(timezone=True)),
        sa.Column("ai_disclosure_consent_at", sa.DateTime(timezone=True)),
        sa.Column("analytics_consent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "auth_rate_limits",
        sa.Column("key", sa.String(400), primary_key=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0"),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "magic_link_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, index=True),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "payment_orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("external_order_id", sa.String(64), nullable=False, unique=True),
        sa.Column("amount_satang", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(8), server_default="THB"),
        sa.Column("source_type", sa.String(32), server_default="promptpay"),
        sa.Column("status", sa.String(32), server_default="pending"),
        sa.Column("omise_charge_id", sa.String(64), unique=True),
        sa.Column("promptpay_qr_uri", sa.Text()),
        sa.Column("is_test", sa.Boolean(), server_default=sa.text("true")),
        sa.Column("mode_slug", sa.String(64), nullable=False),
        sa.Column("utm_channel", sa.String(64)),
        sa.Column("utm_payload", sa.JSON()),
        sa.Column("provider", sa.String(32), server_default="omise"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "entitlements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("payment_order_id", sa.Uuid(), sa.ForeignKey("payment_orders.id"), nullable=False, unique=True),
        sa.Column("messages_total", sa.Integer(), nullable=False),
        sa.Column("messages_remaining", sa.Integer(), nullable=False),
        sa.Column("mode_slug", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "coaching_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("entitlement_id", sa.Uuid(), sa.ForeignKey("entitlements.id"), nullable=False),
        sa.Column("mode_slug", sa.String(64), nullable=False),
        sa.Column("locale", sa.String(8), server_default="en"),
        sa.Column("finished_early", sa.Boolean(), server_default=sa.text("false")),
        sa.Column("summary_json", sa.JSON()),
        sa.Column("satisfaction_rating", sa.Integer()),
        sa.Column("reported_benefit", sa.Text()),
        sa.Column("session_spend_usd", sa.Float(), server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "coaching_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("coaching_sessions.id"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("user_text", sa.Text()),
        sa.Column("assistant_text", sa.Text()),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("credit_deducted", sa.Boolean(), server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("session_id", "idempotency_key", name="uq_session_idempotency"),
    )
    op.create_table(
        "ai_usage_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("coaching_sessions.id"), nullable=False),
        sa.Column("call_type", sa.String(32), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), server_default="0"),
        sa.Column("completion_tokens", sa.Integer(), server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "payment_webhook_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("event_id", sa.String(128), nullable=False, unique=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "spend_budgets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cumulative_spend_usd", sa.Float(), server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "analytics_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid()),
        sa.Column("event_name", sa.String(64), nullable=False),
        sa.Column("properties", sa.JSON()),
        sa.Column("utm_channel", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )


def downgrade() -> None:
    for t in (
        "analytics_events",
        "spend_budgets",
        "payment_webhook_events",
        "ai_usage_logs",
        "coaching_messages",
        "coaching_sessions",
        "entitlements",
        "payment_orders",
        "magic_link_tokens",
        "auth_rate_limits",
        "users",
    ):
        op.drop_table(t)
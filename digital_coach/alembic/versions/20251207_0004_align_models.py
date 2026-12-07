"""Align PostgreSQL schema with SQLAlchemy models (JSONB, enums, indexes).

Revision ID: 20251207_0004
Revises: 20251207_0003
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20251207_0004"
down_revision = "20251207_0003"
branch_labels = None
depends_on = None


def _enum_vals(name: str, vals: tuple[str, ...]) -> None:
    quoted = ", ".join(f"'{v}'" for v in vals)
    op.execute(
        sa.text(
            f"""
            DO $$ BEGIN
              CREATE TYPE {name} AS ENUM ({quoted});
            EXCEPTION
              WHEN duplicate_object THEN NULL;
            END $$;
            """
        )
    )


def _is_varchar(insp, table: str, column: str) -> bool:
    for c in insp.get_columns(table):
        if c["name"] == column:
            t = c["type"]
            return isinstance(t, sa.String) or getattr(t, "length", None) is not None
    return False


def _to_jsonb(insp, table: str, column: str) -> None:
    if table not in insp.get_table_names():
        return
    for c in insp.get_columns(table):
        if c["name"] == column and not isinstance(c["type"], postgresql.JSONB):
            op.alter_column(
                table,
                column,
                existing_type=sa.JSON(),
                type_=postgresql.JSONB(astext_type=sa.Text()),
                postgresql_using=f"{column}::jsonb",
            )
            break


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    insp = sa.inspect(bind)

    if "auth_rate_limits" not in insp.get_table_names():
        op.create_table(
            "auth_rate_limits",
            sa.Column("key", sa.String(400), primary_key=True),
            sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        )

    po_cols = {c["name"] for c in insp.get_columns("payment_orders")}
    if "promptpay_qr_uri" not in po_cols:
        op.add_column("payment_orders", sa.Column("promptpay_qr_uri", sa.Text()))
    user_cols = {c["name"] for c in insp.get_columns("users")}
    if "ai_disclosure_consent_at" not in user_cols:
        op.add_column("users", sa.Column("ai_disclosure_consent_at", sa.DateTime(timezone=True)))
    if "analytics_consent_at" not in user_cols:
        op.add_column("users", sa.Column("analytics_consent_at", sa.DateTime(timezone=True)))

    _enum_vals(
        "paymentstatus",
        ("pending", "successful", "failed", "expired", "cancelled", "refunded"),
    )
    _enum_vals("messagestatus", ("processed", "failed", "crisis_routed", "safety_check"))
    _enum_vals(
        "spendreservationstatus",
        ("pending", "committed", "released", "expired", "uncertain"),
    )

    op.execute("ALTER TYPE messagestatus ADD VALUE IF NOT EXISTS 'safety_check'")

    _to_jsonb(insp, "payment_orders", "utm_payload")
    if _is_varchar(insp, "payment_orders", "status"):
        op.alter_column("payment_orders", "status", server_default=None)
        op.alter_column(
            "payment_orders",
            "status",
            existing_type=sa.String(32),
            type_=postgresql.ENUM(name="paymentstatus", create_type=False),
            postgresql_using="status::paymentstatus",
            nullable=False,
        )
        op.alter_column(
            "payment_orders",
            "status",
            server_default=sa.text("'pending'::paymentstatus"),
        )

    _to_jsonb(insp, "coaching_sessions", "summary_json")
    _to_jsonb(insp, "coaching_sessions", "session_memory_json")

    if _is_varchar(insp, "coaching_messages", "status"):
        op.alter_column(
            "coaching_messages",
            "status",
            existing_type=sa.String(32),
            type_=postgresql.ENUM(name="messagestatus", create_type=False),
            postgresql_using="status::messagestatus",
            nullable=False,
        )

    _to_jsonb(insp, "payment_webhook_events", "payload")
    _to_jsonb(insp, "analytics_events", "properties")

    if "spend_reservations" in insp.get_table_names() and _is_varchar(insp, "spend_reservations", "status"):
        op.alter_column("spend_reservations", "status", server_default=None)
        op.alter_column(
            "spend_reservations",
            "status",
            existing_type=sa.String(32),
            type_=postgresql.ENUM(name="spendreservationstatus", create_type=False),
            postgresql_using="status::spendreservationstatus",
            nullable=False,
        )
        op.alter_column(
            "spend_reservations",
            "status",
            server_default=sa.text("'pending'::spendreservationstatus"),
        )

    op.execute(sa.text("ALTER TABLE payment_orders DROP CONSTRAINT IF EXISTS payment_orders_external_order_id_key"))
    op.execute(sa.text("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_email_key"))
    if not any(i["name"] == "ix_payment_orders_user_id" for i in insp.get_indexes("payment_orders")):
        op.create_index("ix_payment_orders_user_id", "payment_orders", ["user_id"], unique=False)
    if not any(i["name"] == "ix_payment_orders_external_order_id" for i in insp.get_indexes("payment_orders")):
        op.create_index(
            "ix_payment_orders_external_order_id", "payment_orders", ["external_order_id"], unique=True
        )
    if not any(i["name"] == "ix_users_email" for i in insp.get_indexes("users")):
        op.create_index("ix_users_email", "users", ["email"], unique=True)
    if "spend_reservations" in insp.get_table_names() and not any(
        i["name"] == "ix_spend_reservations_session_id" for i in insp.get_indexes("spend_reservations")
    ):
        op.create_index("ix_spend_reservations_session_id", "spend_reservations", ["session_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.drop_index("ix_spend_reservations_session_id", table_name="spend_reservations")
    op.drop_index("ix_users_email", table_name="users")
    op.create_unique_constraint("users_email_key", "users", ["email"])
    op.drop_index("ix_payment_orders_external_order_id", table_name="payment_orders")
    op.create_unique_constraint("payment_orders_external_order_id_key", "payment_orders", ["external_order_id"])
    op.drop_index("ix_payment_orders_user_id", table_name="payment_orders")
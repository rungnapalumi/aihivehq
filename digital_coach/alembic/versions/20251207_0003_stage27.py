"""stage 2.7 enums and reservation request_id

Revision ID: 20251207_0003
Revises: 20251206_0002
"""

from alembic import op
import sqlalchemy as sa

revision = "20251207_0003"
down_revision = "20251206_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("spend_reservations") as batch:
            batch.add_column(sa.Column("request_id", sa.String(128), nullable=True))
            batch.create_unique_constraint("uq_spend_res_request_id", ["request_id"])
    else:
        op.add_column("spend_reservations", sa.Column("request_id", sa.String(128), nullable=True))
        op.create_unique_constraint("uq_spend_res_request_id", "spend_reservations", ["request_id"])


def downgrade() -> None:
    op.drop_constraint("uq_spend_res_request_id", "spend_reservations", type_="unique")
    op.drop_column("spend_reservations", "request_id")
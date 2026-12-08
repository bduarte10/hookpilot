"""Independent outbound signing secret per endpoint.

Revision ID: 0003_outbound_signing_secret
Revises: 0002_phase2_schema_drift
Create Date: 2026-12-08 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_outbound_signing_secret"
down_revision: str | Sequence[str] | None = "0002_phase2_schema_drift"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add outbound secret columns, backfilled with a copy of signing_secret."""
    op.add_column("endpoints", sa.Column("outbound_secret", sa.String(length=128), nullable=True))
    op.add_column(
        "endpoints",
        sa.Column("outbound_previous_secret", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "endpoints",
        sa.Column("outbound_previous_secret_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Receivers of existing endpoints already hold signing_secret, so copying keeps them working.
    op.execute("UPDATE endpoints SET outbound_secret = signing_secret")
    with op.batch_alter_table("endpoints") as batch:
        batch.alter_column("outbound_secret", existing_type=sa.String(length=128), nullable=False)


def downgrade() -> None:
    """Drop the outbound secret columns."""
    with op.batch_alter_table("endpoints") as batch:
        batch.drop_column("outbound_previous_secret_expires_at")
        batch.drop_column("outbound_previous_secret")
        batch.drop_column("outbound_secret")

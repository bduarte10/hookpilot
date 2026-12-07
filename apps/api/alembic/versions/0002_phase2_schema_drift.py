"""Phase 2 schema drift baselines and alerts tables.

Revision ID: 0002_phase2_schema_drift
Revises: 0001_phase1_core_tables
Create Date: 2026-12-06 21:48:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002_phase2_schema_drift"
down_revision: str | Sequence[str] | None = "0001_phase1_core_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create endpoint_schema_baselines and schema_drift_alerts tables."""
    op.create_table(
        "endpoint_schema_baselines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("endpoint_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column(
            "inferred_schema",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["endpoint_id"], ["endpoints.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "endpoint_id",
            "event_type",
            name="uq_schema_baseline_endpoint_event_type",
        ),
    )
    op.create_index(
        op.f("ix_endpoint_schema_baselines_endpoint_id"),
        "endpoint_schema_baselines",
        ["endpoint_id"],
        unique=False,
    )

    op.create_table(
        "schema_drift_alerts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("endpoint_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column(
            "diffs",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["endpoint_id"], ["endpoints.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["event_id"], ["webhook_events.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_schema_drift_alerts_endpoint_id"),
        "schema_drift_alerts",
        ["endpoint_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_schema_drift_alerts_event_id"),
        "schema_drift_alerts",
        ["event_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_schema_drift_alerts_status"),
        "schema_drift_alerts",
        ["status"],
        unique=False,
    )


def downgrade() -> None:
    """Drop schema_drift_alerts and endpoint_schema_baselines tables."""
    op.drop_index(op.f("ix_schema_drift_alerts_status"), table_name="schema_drift_alerts")
    op.drop_index(op.f("ix_schema_drift_alerts_event_id"), table_name="schema_drift_alerts")
    op.drop_index(op.f("ix_schema_drift_alerts_endpoint_id"), table_name="schema_drift_alerts")
    op.drop_table("schema_drift_alerts")

    op.drop_index(
        op.f("ix_endpoint_schema_baselines_endpoint_id"),
        table_name="endpoint_schema_baselines",
    )
    op.drop_table("endpoint_schema_baselines")

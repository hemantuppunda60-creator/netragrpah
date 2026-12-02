"""Cross alerts, access requests, and notifications schema (spec §6.8).

Revision ID: 0005_alerts_access_notifications
Revises: 0004_analysis_runs_and_graph
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_alerts_access_notifications"
down_revision = "0004_analysis_runs_and_graph"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cross_alerts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("matched_case_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("matched_branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_key_hash", sa.Text(), nullable=False),
        sa.Column("masked_value", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="open"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"]),
        sa.ForeignKeyConstraint(["matched_case_id"], ["cases.id"]),
        sa.ForeignKeyConstraint(["matched_branch_id"], ["org_units.id"]),
        sa.CheckConstraint(
            "state IN ('open','seen','requested','dismissed')",
            name="ck_cross_alerts_state",
        ),
        sa.UniqueConstraint(
            "case_id",
            "matched_case_id",
            "entity_type",
            "entity_key_hash",
            name="uq_cross_alerts_pair",
        ),
    )

    op.create_table(
        "access_requests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("requester_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_alert_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("decided_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["requester_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"]),
        sa.ForeignKeyConstraint(["from_alert_id"], ["cross_alerts.id"]),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"]),
        sa.CheckConstraint(
            "state IN ('pending','approved','denied','expired','revoked')",
            name="ck_access_requests_state",
        ),
    )
    op.create_index(
        "ix_access_active",
        "access_requests",
        ["requester_id", "case_id"],
        postgresql_where=sa.text("state = 'approved'"),
    )

    op.create_table(
        "notifications",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("read_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_notif_user",
        "notifications",
        ["user_id", "read_at", sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_notif_user", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_access_active", table_name="access_requests")
    op.drop_table("access_requests")
    op.drop_table("cross_alerts")

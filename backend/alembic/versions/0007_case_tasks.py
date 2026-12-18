"""Case task assignment schema and task permissions (extension beyond spec).

Revision ID: 0007_case_tasks
Revises: 0006_reports_and_chat
Create Date: 2026-12-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_case_tasks"
down_revision = "0006_reports_and_chat"
branch_labels = None
depends_on = None

_SEED_PERMS = [
    ("investigating_officer", "task.create"),
    ("investigating_officer", "task.update"),
    ("investigating_officer", "task.approve"),
    ("crime_analyst", "task.update"),
    ("station_operator", "task.update"),
    ("administrator", "task.stats_view"),
]


def upgrade() -> None:
    op.create_table(
        "case_tasks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("assigned_to", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("priority", sa.Text(), nullable=False, server_default="medium"),
        sa.Column("status", sa.Text(), nullable=False, server_default="To Do"),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
        sa.CheckConstraint(
            "status IN ('To Do', 'In Progress', 'Testing', 'Completed')",
            name="ck_case_tasks_status",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_case_tasks_priority",
        ),
    )
    op.create_index("ix_case_tasks_case_id", "case_tasks", ["case_id"])
    op.create_index("ix_case_tasks_assigned_status", "case_tasks", ["assigned_to", "status"])
    op.create_index("ix_case_tasks_due_date", "case_tasks", ["due_date"])

    conn = op.get_bind()
    existing_count = conn.execute(sa.text("SELECT COUNT(*) FROM role_permissions")).scalar() or 0
    if existing_count > 0:
        for role, perm_key in _SEED_PERMS:
            conn.execute(
                sa.text(
                    "INSERT INTO role_permissions (role, permission_key) "
                    "VALUES (:r, :p) ON CONFLICT DO NOTHING"
                ),
                {"r": role, "p": perm_key},
            )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_key IN "
            "('task.create', 'task.update', 'task.approve', 'task.stats_view')"
        )
    )
    op.drop_index("ix_case_tasks_due_date", table_name="case_tasks")
    op.drop_index("ix_case_tasks_assigned_status", table_name="case_tasks")
    op.drop_index("ix_case_tasks_case_id", table_name="case_tasks")
    op.drop_table("case_tasks")

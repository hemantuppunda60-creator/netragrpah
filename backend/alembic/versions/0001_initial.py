"""Initial schema: enums, counters, org, users, auth, config, audit, outbox.

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-29
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Extensions ────────────────────────────────────────────────────────────
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # ── Enums ─────────────────────────────────────────────────────────────────
    op.execute(
        "CREATE TYPE role_code AS ENUM "
        "('station_operator','investigating_officer','crime_analyst','administrator')"
    )
    op.execute(
        "CREATE TYPE person_status AS ENUM "
        "('recorded','suspect','accused','convicted')"
    )
    op.execute(
        "CREATE TYPE sharing_level AS ENUM ('branch','district','state')"
    )
    op.execute(
        "CREATE TYPE org_level AS ENUM ('state','district','branch')"
    )

    # ── counters ──────────────────────────────────────────────────────────────
    op.create_table(
        "counters",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("key"),
    )

    # ── org_units ─────────────────────────────────────────────────────────────
    op.create_table(
        "org_units",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("level", sa.Enum("state", "district", "branch", name="org_level", create_type=False), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("state_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("district_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("lng", sa.Numeric(9, 6), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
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
        sa.UniqueConstraint("code"),
        sa.ForeignKeyConstraint(["parent_id"], ["org_units.id"]),
        sa.ForeignKeyConstraint(["state_id"], ["org_units.id"]),
        sa.ForeignKeyConstraint(["district_id"], ["org_units.id"]),
        sa.CheckConstraint(
            "(level = 'state' AND parent_id IS NULL) OR (level <> 'state' AND parent_id IS NOT NULL)",
            name="ck_org_level_parent",
        ),
    )
    op.create_index("ix_org_parent", "org_units", ["parent_id"])

    # ── users ─────────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("officer_id", sa.Text(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("rank_title", sa.Text(), nullable=True),
        sa.Column("phone", sa.Text(), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "station_operator",
                "investigating_officer",
                "crime_analyst",
                "administrator",
                name="role_code",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "must_change_password", sa.Boolean(), nullable=False, server_default="true"
        ),
        sa.Column("totp_secret", sa.Text(), nullable=True),
        sa.Column("totp_enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_login_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.UniqueConstraint("officer_id"),
        sa.UniqueConstraint("email"),
        sa.ForeignKeyConstraint(["branch_id"], ["org_units.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
    )

    # ── refresh_tokens ────────────────────────────────────────────────────────
    op.create_table(
        "refresh_tokens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column(
            "issued_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )

    # ── role_permissions ──────────────────────────────────────────────────────
    op.create_table(
        "role_permissions",
        sa.Column(
            "role",
            sa.Enum(
                "station_operator",
                "investigating_officer",
                "crime_analyst",
                "administrator",
                name="role_code",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("permission_key", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("role", "permission_key"),
    )

    # ── system_settings ───────────────────────────────────────────────────────
    op.create_table(
        "system_settings",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column(
            "value",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("value_type", sa.Text(), nullable=False),
        sa.Column("min_value", sa.Numeric(), nullable=True),
        sa.Column("max_value", sa.Numeric(), nullable=True),
        sa.Column("group_name", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("key"),
        sa.CheckConstraint(
            "value_type IN ('int','number','bool','string','json')",
            name="ck_settings_value_type",
        ),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"]),
    )

    # ── system_settings_history ───────────────────────────────────────────────
    op.create_table(
        "system_settings_history",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("old_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("new_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "changed_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"]),
    )

    # ── option_lists ──────────────────────────────────────────────────────────
    op.create_table(
        "option_lists",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("list_key", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "meta",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("list_key", "value"),
    )

    # ── custom_field_defs ─────────────────────────────────────────────────────
    op.create_table(
        "custom_field_defs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("entity", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("field_type", sa.Text(), nullable=False),
        sa.Column("choices", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("is_required", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "view_roles",
            postgresql.ARRAY(
                sa.Enum(
                    "station_operator",
                    "investigating_officer",
                    "crime_analyst",
                    "administrator",
                    name="role_code",
                    create_type=False,
                )
            ),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "edit_roles",
            postgresql.ARRAY(
                sa.Enum(
                    "station_operator",
                    "investigating_officer",
                    "crime_analyst",
                    "administrator",
                    name="role_code",
                    create_type=False,
                )
            ),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entity", "key"),
        sa.CheckConstraint(
            "entity IN ('person','case')", name="ck_cfd_entity"
        ),
        sa.CheckConstraint(
            "field_type IN ('text','number','date','choice','boolean')",
            name="ck_cfd_field_type",
        ),
    )

    # ── extraction_rules ──────────────────────────────────────────────────────
    op.create_table(
        "extraction_rules",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("pattern", sa.Text(), nullable=True),
        sa.Column("normaliser", sa.Text(), nullable=False, server_default="'none'"),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False, server_default="0.80"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("kind IN ('regex','dictionary')", name="ck_erule_kind"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"]),
    )

    # ── dictionary_terms ──────────────────────────────────────────────────────
    op.create_table(
        "dictionary_terms",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("dictionary", sa.Text(), nullable=False),
        sa.Column("term", sa.Text(), nullable=False),
        sa.Column("canonical", sa.Text(), nullable=True),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False, server_default="'admin'"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dictionary", "term"),
        sa.CheckConstraint(
            "source IN ('admin','learned')", name="ck_dict_source"
        ),
    )

    # ── dashboard_layouts ─────────────────────────────────────────────────────
    op.create_table(
        "dashboard_layouts",
        sa.Column(
            "role",
            sa.Enum(
                "station_operator",
                "investigating_officer",
                "crime_analyst",
                "administrator",
                name="role_code",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "widgets",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("role"),
    )

    # ── import_templates ──────────────────────────────────────────────────────
    op.create_table(
        "import_templates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("record_type", sa.Text(), nullable=False),
        sa.Column("mapping", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "options",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("record_type", "name"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
    )

    # ── audit_log ─────────────────────────────────────────────────────────────
    op.create_table(
        "audit_log",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column(
            "ts",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("officer_id", sa.Text(), nullable=True),
        sa.Column("role", sa.Text(), nullable=True),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("object_type", sa.Text(), nullable=True),
        sa.Column("object_id", sa.Text(), nullable=True),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "outcome",
            sa.Text(),
            nullable=False,
            server_default="'allowed'",
        ),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("prev_hash", sa.Text(), nullable=True),
        sa.Column("row_hash", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "outcome IN ('allowed','denied','error')", name="ck_audit_outcome"
        ),
    )
    op.create_index("ix_audit_ts", "audit_log", [sa.text("ts DESC")])
    op.create_index("ix_audit_user", "audit_log", ["user_id", sa.text("ts DESC")])
    op.create_index("ix_audit_case", "audit_log", ["case_id", sa.text("ts DESC")])
    op.create_index("ix_audit_action", "audit_log", ["action", sa.text("ts DESC")])

    # Immutability triggers
    op.execute(
        """
        CREATE FUNCTION audit_log_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'audit_log is append-only'; END $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_no_change
          BEFORE UPDATE OR DELETE ON audit_log
          FOR EACH ROW EXECUTE FUNCTION audit_log_immutable()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_no_truncate
          BEFORE TRUNCATE ON audit_log
          FOR EACH STATEMENT EXECUTE FUNCTION audit_log_immutable()
        """
    )

    # ── change_events ─────────────────────────────────────────────────────────
    op.create_table(
        "change_events",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("entity_ref", sa.Text(), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("picked_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("done_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_change_pending",
        "change_events",
        ["id"],
        postgresql_where=sa.text("done_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("change_events")
    op.execute("DROP INDEX IF EXISTS ix_audit_action")
    op.execute("DROP INDEX IF EXISTS ix_audit_case")
    op.execute("DROP INDEX IF EXISTS ix_audit_user")
    op.execute("DROP INDEX IF EXISTS ix_audit_ts")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_no_truncate ON audit_log")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_no_change ON audit_log")
    op.execute("DROP FUNCTION IF EXISTS audit_log_immutable()")
    op.drop_table("audit_log")
    op.drop_table("import_templates")
    op.drop_table("dashboard_layouts")
    op.drop_table("dictionary_terms")
    op.drop_table("extraction_rules")
    op.drop_table("custom_field_defs")
    op.drop_table("option_lists")
    op.drop_table("system_settings_history")
    op.drop_table("system_settings")
    op.drop_table("role_permissions")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
    op.drop_index("ix_org_parent", table_name="org_units")
    op.drop_table("org_units")
    op.drop_table("counters")
    op.execute("DROP TYPE IF EXISTS org_level")
    op.execute("DROP TYPE IF EXISTS sharing_level")
    op.execute("DROP TYPE IF EXISTS person_status")
    op.execute("DROP TYPE IF EXISTS role_code")

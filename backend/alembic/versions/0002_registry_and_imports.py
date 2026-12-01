"""Registry and import_jobs schema (spec §6.5 & §6.8).

Revision ID: 0002_registry_and_imports
Revises: 0001_initial
Create Date: 2026-11-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_registry_and_imports"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── persons ───────────────────────────────────────────────────────────────
    op.create_table(
        "persons",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("person_code", sa.Text(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column(
            "aliases",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("gender", sa.Text(), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("approx_age", sa.Integer(), nullable=True),
        sa.Column("address_text", sa.Text(), nullable=True),
        sa.Column("photo_object_key", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(
                "recorded",
                "suspect",
                "accused",
                "convicted",
                name="person_status",
                create_type=False,
            ),
            nullable=False,
            server_default="recorded",
        ),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("status_changed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status_changed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("source_branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "sharing_level",
            postgresql.ENUM(
                "branch",
                "district",
                "state",
                name="sharing_level",
                create_type=False,
            ),
            nullable=False,
            server_default="branch",
        ),
        sa.Column("external_ref", sa.Text(), nullable=True),
        sa.Column("last_verified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "crime_categories",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "attributes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("merged_into_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default="false"),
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
        sa.UniqueConstraint("person_code"),
        sa.ForeignKeyConstraint(["status_changed_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["source_branch_id"], ["org_units.id"]),
        sa.ForeignKeyConstraint(["verified_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["merged_into_id"], ["persons.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.CheckConstraint(
            "status = 'recorded' OR status_reason IS NOT NULL",
            name="ck_person_status_reason",
        ),
    )
    op.execute(
        "CREATE INDEX ix_persons_name_trgm ON persons USING gin (normalized_name gin_trgm_ops)"
    )
    op.create_index("ix_persons_branch", "persons", ["source_branch_id"])
    op.create_index(
        "ix_persons_status",
        "persons",
        ["status"],
        postgresql_where=sa.text("NOT is_deleted"),
    )
    op.create_index(
        "ix_persons_external_ref",
        "persons",
        ["external_ref"],
        unique=True,
        postgresql_where=sa.text("external_ref IS NOT NULL AND NOT is_deleted"),
    )

    # ── identifiers ───────────────────────────────────────────────────────────
    op.create_table(
        "identifiers",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("person_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False, server_default="registry"),
        sa.Column("source_branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["person_id"], ["persons.id"]),
        sa.ForeignKeyConstraint(["source_branch_id"], ["org_units.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.CheckConstraint(
            "kind IN ('phone','vehicle','bank_account','email','id_document')",
            name="ck_ident_kind",
        ),
        sa.CheckConstraint(
            "source IN ('registry','import','case','merge')",
            name="ck_ident_source",
        ),
        sa.UniqueConstraint("person_id", "kind", "normalized_value"),
    )
    op.create_index("ix_ident_lookup", "identifiers", ["kind", "normalized_value"])

    # ── person_relations ──────────────────────────────────────────────────────
    op.create_table(
        "person_relations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("person_a", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("person_b", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relation_type", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("source_case_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["person_a"], ["persons.id"]),
        sa.ForeignKeyConstraint(["person_b"], ["persons.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.CheckConstraint("person_a <> person_b", name="ck_person_rel_distinct"),
    )

    # ── duplicate_candidates ──────────────────────────────────────────────────
    op.create_table(
        "duplicate_candidates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("person_a", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("person_b", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("score", sa.Numeric(4, 3), nullable=False),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["person_a"], ["persons.id"]),
        sa.ForeignKeyConstraint(["person_b"], ["persons.id"]),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"]),
        sa.CheckConstraint(
            "state IN ('pending','merged','rejected')",
            name="ck_dup_state",
        ),
        sa.CheckConstraint("person_a < person_b", name="ck_dup_ordered"),
        sa.UniqueConstraint("person_a", "person_b"),
    )

    # ── person_merges ─────────────────────────────────────────────────────────
    op.create_table(
        "person_merges",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("kept_person_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("merged_person_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("merged_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "merged_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["kept_person_id"], ["persons.id"]),
        sa.ForeignKeyConstraint(["merged_person_id"], ["persons.id"]),
        sa.ForeignKeyConstraint(["merged_by"], ["users.id"]),
    )

    # ── import_jobs ───────────────────────────────────────────────────────────
    op.create_table(
        "import_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("record_type", sa.Text(), nullable=False),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("mapping", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "options",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default="uploaded"),
        sa.Column("total_rows", sa.Integer(), nullable=True),
        sa.Column("ok_rows", sa.Integer(), nullable=True),
        sa.Column("error_rows", sa.Integer(), nullable=True),
        sa.Column(
            "errors",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("finished_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["template_id"], ["import_templates.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.CheckConstraint(
            "status IN ('uploaded','validated','running','done','failed','cancelled')",
            name="ck_import_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("import_jobs")
    op.drop_table("person_merges")
    op.drop_table("duplicate_candidates")
    op.drop_table("person_relations")
    op.drop_index("ix_ident_lookup", table_name="identifiers")
    op.drop_table("identifiers")
    op.drop_index("ix_persons_external_ref", table_name="persons")
    op.drop_index("ix_persons_status", table_name="persons")
    op.drop_index("ix_persons_branch", table_name="persons")
    op.execute("DROP INDEX IF EXISTS ix_persons_name_trgm")
    op.drop_table("persons")

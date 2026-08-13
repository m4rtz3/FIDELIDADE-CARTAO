"""schema inicial

Revision ID: 0001
Revises:
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=32)


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    op.create_table(
        "users",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    op.create_table(
        "tenants",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("cnpj", sa.String(14), nullable=False),
        sa.Column("legal_name", sa.String(200), nullable=False),
        sa.Column("trade_name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("status", _enum("tenant_status", "active", "suspended", "deleted"), nullable=False, server_default="active"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="America/Sao_Paulo"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
        sa.UniqueConstraint("cnpj", name="uq_tenants_cnpj"),
        sa.UniqueConstraint("slug", name="uq_tenants_slug"),
    )

    op.create_table(
        "memberships",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("role", _enum("membership_role", "owner", "admin", "staff", "viewer"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_memberships"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_memberships_user_id_users", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_memberships_tenant_id_tenants", ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "tenant_id", name="uq_memberships_user_id_tenant_id"),
    )
    op.create_index("ix_memberships_tenant_id", "memberships", ["tenant_id"])
    op.create_index("ix_memberships_tenant_id_role", "memberships", ["tenant_id", "role"])

    op.create_table(
        "card_templates",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by_user_id", UUID, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_card_templates"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_card_templates_tenant_id_tenants", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], name="fk_card_templates_created_by_user_id_users", ondelete="SET NULL"),
    )
    op.create_index("ix_card_templates_tenant_id_archived", "card_templates", ["tenant_id", "archived"])

    op.create_table(
        "card_template_versions",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("template_id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("status", _enum("template_version_status", "draft", "published", "archived"), nullable=False, server_default="draft"),
        sa.Column("design", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("stamp_goal", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("stamp_mode", _enum("stamp_mode", "store_qr", "customer_qr", "both"), nullable=False, server_default="both"),
        sa.Column("stamp_cooldown_seconds", sa.Integer(), nullable=False, server_default="1800"),
        sa.Column("max_stamps_per_day", sa.Integer(), nullable=True),
        sa.Column("card_validity_days", sa.Integer(), nullable=True),
        sa.Column("reward_label", sa.String(200), nullable=False),
        sa.Column("rules", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("enrollment_code", sa.String(24), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by_user_id", UUID, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_card_template_versions"),
        sa.ForeignKeyConstraint(["template_id"], ["card_templates.id"], name="fk_card_template_versions_template_id_card_templates", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_card_template_versions_tenant_id_tenants", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["published_by_user_id"], ["users.id"], name="fk_card_template_versions_published_by_user_id_users", ondelete="SET NULL"),
        sa.UniqueConstraint("template_id", "version_no", name="uq_card_template_versions_template_id_version_no"),
        sa.UniqueConstraint("enrollment_code", name="uq_card_template_versions_enrollment_code"),
        sa.CheckConstraint("stamp_goal BETWEEN 1 AND 100", name="stamp_goal_range"),
        sa.CheckConstraint("enrollment_code IS NOT NULL OR status <> 'published'", name="published_needs_enrollment_code"),
    )
    op.create_index(
        "uq_card_template_versions_one_published",
        "card_template_versions",
        ["template_id"],
        unique=True,
        postgresql_where=sa.text("status = 'published'"),
    )
    op.create_index("ix_card_template_versions_tenant_id_status", "card_template_versions", ["tenant_id", "status"])

    op.create_table(
        "customers",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("phone_e164", sa.String(20), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("display_name", sa.String(120), nullable=True),
        sa.Column("rotating_secret", sa.LargeBinary(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_customers"),
        sa.UniqueConstraint("phone_e164", name="uq_customers_phone_e164"),
        sa.UniqueConstraint("email", name="uq_customers_email"),
        sa.CheckConstraint("phone_e164 IS NOT NULL OR email IS NOT NULL", name="needs_phone_or_email"),
    )

    op.create_table(
        "customer_cards",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("customer_id", UUID, nullable=False),
        sa.Column("template_version_id", UUID, nullable=False),
        sa.Column("status", _enum("customer_card_status", "active", "completed", "redeemed", "expired"), nullable=False, server_default="active"),
        sa.Column("stamp_balance", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_stamped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_customer_cards"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_customer_cards_tenant_id_tenants", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], name="fk_customer_cards_customer_id_customers", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["template_version_id"], ["card_template_versions.id"], name="fk_customer_cards_template_version_id_card_template_versions", ondelete="RESTRICT"),
    )
    op.create_index(
        "uq_customer_cards_one_active",
        "customer_cards",
        ["customer_id", "template_version_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index("ix_customer_cards_tenant_id_status", "customer_cards", ["tenant_id", "status"])
    op.create_index("ix_customer_cards_customer_id", "customer_cards", ["customer_id"])

    op.create_table(
        "stamp_tokens",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("mode", _enum("token_mode", "store_qr", "customer_qr"), nullable=False),
        sa.Column("issued_by_user_id", UUID, nullable=True),
        sa.Column("card_id", UUID, nullable=True),
        sa.Column("template_version_id", UUID, nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_by_card_id", UUID, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_stamp_tokens"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_stamp_tokens_tenant_id_tenants", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["issued_by_user_id"], ["users.id"], name="fk_stamp_tokens_issued_by_user_id_users", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["card_id"], ["customer_cards.id"], name="fk_stamp_tokens_card_id_customer_cards", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["consumed_by_card_id"], ["customer_cards.id"], name="fk_stamp_tokens_consumed_by_card_id_customer_cards", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["template_version_id"], ["card_template_versions.id"], name="fk_stamp_tokens_template_version_id_card_template_versions", ondelete="CASCADE"),
        sa.UniqueConstraint("token_hash", name="uq_stamp_tokens_token_hash"),
        sa.CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
    )
    op.create_index("ix_stamp_tokens_tenant_id_expires_at", "stamp_tokens", ["tenant_id", "expires_at"])

    op.create_table(
        "stamp_events",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("card_id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source", _enum("stamp_source", "store_qr", "customer_qr", "manual", "adjustment"), nullable=False),
        sa.Column("staff_user_id", UUID, nullable=True),
        sa.Column("token_id", UUID, nullable=True),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("context", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_stamp_events"),
        sa.ForeignKeyConstraint(["card_id"], ["customer_cards.id"], name="fk_stamp_events_card_id_customer_cards", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_stamp_events_tenant_id_tenants", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_user_id"], ["users.id"], name="fk_stamp_events_staff_user_id_users", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["token_id"], ["stamp_tokens.id"], name="fk_stamp_events_token_id_stamp_tokens", ondelete="SET NULL"),
        sa.UniqueConstraint("card_id", "seq", name="uq_stamp_events_card_id_seq"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_stamp_events_tenant_id_idempotency_key"),
        sa.CheckConstraint("delta <> 0", name="delta_not_zero"),
    )
    op.create_index("ix_stamp_events_tenant_id_created_at", "stamp_events", ["tenant_id", "created_at"])

    op.create_table(
        "redemptions",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("card_id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("reward_label", sa.String(200), nullable=False),
        sa.Column("staff_user_id", UUID, nullable=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_redemptions"),
        sa.ForeignKeyConstraint(["card_id"], ["customer_cards.id"], name="fk_redemptions_card_id_customer_cards", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_redemptions_tenant_id_tenants", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_user_id"], ["users.id"], name="fk_redemptions_staff_user_id_users", ondelete="SET NULL"),
        sa.UniqueConstraint("card_id", name="uq_redemptions_card_id"),
    )
    op.create_index("ix_redemptions_tenant_id_created_at", "redemptions", ["tenant_id", "created_at"])


def downgrade() -> None:
    for table in (
        "redemptions",
        "stamp_events",
        "stamp_tokens",
        "customer_cards",
        "customers",
        "card_template_versions",
        "card_templates",
        "memberships",
        "tenants",
        "users",
    ):
        op.drop_table(table)

"""verificacao de cnpj

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    status = sa.Enum(
        "verificado", "nao_verificado", "irregular",
        name="cnpj_verification_status", native_enum=False, length=32,
    )
    op.add_column(
        "tenants",
        sa.Column("cnpj_status", status, nullable=False, server_default="nao_verificado"),
    )
    op.add_column(
        "tenants", sa.Column("cnpj_verified_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Razao social como consta na Receita. Fica separada do que a pessoa
    # digitou: se divergir, a da Receita e a verdadeira.
    op.add_column(
        "tenants", sa.Column("official_name", sa.String(200), nullable=True)
    )
    # Permite achar rapido os cadastros que entraram sem verificacao (API fora
    # do ar) para revisar depois.
    op.create_index(
        "ix_tenants_cnpj_status_pendente",
        "tenants",
        ["created_at"],
        postgresql_where=sa.text("cnpj_status = 'nao_verificado'"),
    )


def downgrade() -> None:
    op.drop_index("ix_tenants_cnpj_status_pendente", table_name="tenants")
    op.drop_column("tenants", "official_name")
    op.drop_column("tenants", "cnpj_verified_at")
    op.drop_column("tenants", "cnpj_status")

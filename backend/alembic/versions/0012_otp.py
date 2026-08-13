"""codigos OTP para o login do cliente

Revision ID: 0012
Revises: 0011

O login do cliente nao tinha segunda etapa: saber o telefone de alguem dava
acesso a carteira dessa pessoa. Esta tabela guarda o codigo de verificacao.

O codigo e gravado como HASH, pelo mesmo motivo dos tokens de carimbo: se o
banco vazar, os codigos em transito nao viram sessoes.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "otp_codes",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        # Telefone ou e-mail. Nao ha FK para customers: o codigo e emitido
        # ANTES de saber se a pessoa ja tem conta.
        sa.Column("destino", sa.String(255), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tentativas", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_otp_codes"),
        sa.CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
    )
    op.create_index("ix_otp_codes_destino_created", "otp_codes", ["destino", "created_at"])

    # Sem RLS: a tabela nao pertence a nenhuma loja nem cliente, e e consultada
    # antes de existir qualquer escopo. O que protege e o hash, a expiracao, o
    # limite de tentativas e o rate limit da rota.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fidelidade_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON otp_codes TO fidelidade_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_otp_codes_destino_created", table_name="otp_codes")
    op.drop_table("otp_codes")

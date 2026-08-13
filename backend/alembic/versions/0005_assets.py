"""assets (imagens do editor)

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("storage_name", sa.String(80), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(60), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("uploaded_by_user_id", UUID, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_assets"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_assets_tenant_id_tenants", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], name="fk_assets_uploaded_by_user_id_users", ondelete="SET NULL"),
        sa.UniqueConstraint("storage_name", name="uq_assets_storage_name"),
    )
    op.create_index("ix_assets_tenant_id_created_at", "assets", ["tenant_id", "created_at"])

    op.execute("ALTER TABLE assets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE assets FORCE ROW LEVEL SECURITY")

    # A loja gerencia so os proprios assets.
    op.execute(
        """
        CREATE POLICY assets_tenant_isolation ON assets
        USING (tenant_id = app_current_tenant())
        WITH CHECK (tenant_id = app_current_tenant());
        """
    )
    # Leitura publica: a imagem aparece impressa num cartao fidelidade e no
    # app de qualquer cliente, entao o ARQUIVO nao e segredo.
    #
    # O `app_current_tenant() IS NULL` e o detalhe que faz a diferenca: sem ele
    # a policy seria permissiva TAMBEM para uma sessao de loja, e a loja B
    # passaria a enxergar a biblioteca de imagens da loja A na listagem do
    # painel. Assim, so a rota publica (que roda sem escopo) le qualquer asset.
    op.execute(
        """
        CREATE POLICY assets_public_read ON assets
        FOR SELECT USING (app_current_tenant() IS NULL);
        """
    )

    # Grants para a role da aplicacao (a tabela nasce depois do setup_app_role).
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fidelidade_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON assets TO fidelidade_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS assets_public_read ON assets")
    op.execute("DROP POLICY IF EXISTS assets_tenant_isolation ON assets")
    op.drop_index("ix_assets_tenant_id_created_at", table_name="assets")
    op.drop_table("assets")

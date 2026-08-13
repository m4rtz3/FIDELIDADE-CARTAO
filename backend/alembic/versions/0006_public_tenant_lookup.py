"""public tenant lookup by CNPJ

Revision ID: 0006
Revises: 0005
Branch Labels: None
Depends On: None
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_tenant_exists(
            p_cnpj text
        ) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER AS $$
            SELECT EXISTS(
                SELECT 1 FROM tenants WHERE cnpj = p_cnpj
            );
        $$;
        """
    )
    op.execute("GRANT EXECUTE ON FUNCTION app_tenant_exists(text) TO fidelidade_app;")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_tenant_exists(text)")

"""public user tenant lookup

Revision ID: 0007
Revises: 0006
Branch Labels: None
Depends On: None
"""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_user_tenants(
            p_user_id uuid
        ) RETURNS TABLE (
            id uuid,
            trade_name text,
            slug text,
            role text
        ) LANGUAGE sql STABLE SECURITY DEFINER AS $$
            SELECT t.id, t.trade_name, t.slug, m.role
            FROM tenants t
            JOIN memberships m ON m.tenant_id = t.id
            WHERE m.user_id = p_user_id
              AND m.is_active
              AND t.status = 'active'
            ORDER BY t.trade_name;
        $$;
        """
    )
    op.execute("GRANT EXECUTE ON FUNCTION app_user_tenants(uuid) TO fidelidade_app;")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_user_tenants(uuid)")

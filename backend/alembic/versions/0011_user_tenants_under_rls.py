"""lojas do usuario no login (sob RLS)

Revision ID: 0011
Revises: 0010

O MESMO PROBLEMA DO LOGIN DO CLIENTE, DO OUTRO LADO

    `memberships` esta sob RLS e so e visivel com `app.tenant_id` setado. Mas
    no login e justamente o contrario: precisamos descobrir QUAIS lojas a
    pessoa tem para so entao escolher o escopo. A consulta voltava vazia e o
    login respondia 403 "usuario sem loja vinculada" mesmo com a senha certa.

    Nao apareceu antes porque no CADASTRO o escopo ja fica setado por
    `app_signup_tenant` — entao criar a loja e entrar em seguida funcionava, e
    so o login numa sessao nova falhava.

MESMA SOLUCAO
    Uma funcao com `SET app.membership_lookup` na definicao: o Postgres liga o
    sinalizador durante a chamada e reverte na saida. A policy que ele libera
    exige o user_id exato como parametro, entao nao da para varrer a tabela.
"""

from __future__ import annotations

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS memberships_login_lookup ON memberships")
    op.execute(
        """
        CREATE POLICY memberships_login_lookup ON memberships
        FOR SELECT
        USING (current_setting('app.membership_lookup', true) = 'on');
        """
    )
    # A consulta faz join com tenants, que tambem esta sob RLS.
    op.execute("DROP POLICY IF EXISTS tenants_login_lookup ON tenants")
    op.execute(
        """
        CREATE POLICY tenants_login_lookup ON tenants
        FOR SELECT
        USING (current_setting('app.membership_lookup', true) = 'on');
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_user_tenants(p_user_id uuid)
        RETURNS TABLE (id uuid, trade_name text, slug text, role text)
        LANGUAGE sql
        STABLE
        SET app.membership_lookup = 'on'
        AS $$
            SELECT t.id,
                   t.trade_name::text,
                   t.slug::text,
                   m.role::text
            FROM memberships m
            JOIN tenants t ON t.id = m.tenant_id
            WHERE m.user_id = p_user_id
              AND m.is_active
              AND t.status = 'active'
            ORDER BY t.trade_name
        $$;
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fidelidade_app') THEN
                GRANT EXECUTE ON FUNCTION app_user_tenants(uuid) TO fidelidade_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_user_tenants(uuid)")
    op.execute("DROP POLICY IF EXISTS tenants_login_lookup ON tenants")
    op.execute("DROP POLICY IF EXISTS memberships_login_lookup ON memberships")

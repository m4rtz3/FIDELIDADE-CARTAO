"""funcoes de signup sob RLS

Revision ID: 0003
Revises: 0002

Com FORCE RLS, `INSERT ... RETURNING id` falha em tenants/customers: o
Postgres aplica a policy de SELECT sobre a linha retornada, e no cadastro
ainda nao existe escopo pra tornar essa linha visivel.

Solucao: gerar o UUID ANTES do insert, setar o escopo da transacao e so
entao inserir. Sem RETURNING, sem SECURITY DEFINER, sem furo.

Bonus: criar loja e vinculo de owner viram uma operacao atomica so.
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_signup_tenant(
            p_cnpj          text,
            p_legal_name    text,
            p_trade_name    text,
            p_slug          text,
            p_owner_user_id uuid,
            p_timezone      text DEFAULT 'America/Sao_Paulo'
        ) RETURNS uuid
        LANGUAGE plpgsql AS $$
        DECLARE
            v_tenant_id uuid := gen_random_uuid();
        BEGIN
            -- Escopo primeiro: a partir daqui as policies enxergam a loja nova.
            PERFORM set_config('app.tenant_id', v_tenant_id::text, true);

            INSERT INTO tenants (id, cnpj, legal_name, trade_name, slug, timezone)
            VALUES (v_tenant_id, p_cnpj, p_legal_name, p_trade_name, p_slug, p_timezone);

            INSERT INTO memberships (tenant_id, user_id, role)
            VALUES (v_tenant_id, p_owner_user_id, 'owner');

            RETURN v_tenant_id;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_register_customer(
            p_phone_e164   text DEFAULT NULL,
            p_email        text DEFAULT NULL,
            p_display_name text DEFAULT NULL
        ) RETURNS uuid
        LANGUAGE plpgsql AS $$
        DECLARE
            v_customer_id uuid := gen_random_uuid();
        BEGIN
            PERFORM set_config('app.customer_id', v_customer_id::text, true);

            INSERT INTO customers (id, phone_e164, email, display_name)
            VALUES (v_customer_id, p_phone_e164, p_email, p_display_name);

            RETURN v_customer_id;
        END;
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_register_customer(text, text, text)")
    op.execute("DROP FUNCTION IF EXISTS app_signup_tenant(text, text, text, text, uuid, text)")

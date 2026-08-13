"""row level security + ledger imutavel

Revision ID: 0002
Revises: 0001

Dois sujeitos acessam o banco:
  - painel da loja  -> app.tenant_id
  - app do cliente  -> app.customer_id
Policies sao PERMISSIVE (OR entre elas), entao cada sujeito enxerga so a
propria fatia. Nenhum dos dois setado = ninguem ve nada (fail closed).
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TENANT_SCOPED = (
    "memberships",
    "card_templates",
    "card_template_versions",
    "customer_cards",
    "stamp_events",
    "stamp_tokens",
    "redemptions",
)

ALL_RLS = TENANT_SCOPED + ("tenants", "customers")


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_tenant() RETURNS uuid
        LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_customer() RETURNS uuid
        LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('app.customer_id', true), '')::uuid
        $$;
        """
    )

    for table in ALL_RLS:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

    # --- Painel da loja ---
    for table in TENANT_SCOPED:
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
            USING (tenant_id = app_current_tenant())
            WITH CHECK (tenant_id = app_current_tenant());
            """
        )

    # --- tenants ---
    op.execute(
        """
        CREATE POLICY tenants_self_read ON tenants
        FOR SELECT USING (id = app_current_tenant());
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_self_update ON tenants
        FOR UPDATE USING (id = app_current_tenant())
        WITH CHECK (id = app_current_tenant());
        """
    )
    # Signup: o id so existe depois do INSERT, entao nao da pra checar contra
    # app.tenant_id. Quem protege aqui e a camada de aplicacao (rota publica
    # de cadastro, com rate limit e validacao de CNPJ).
    op.execute("CREATE POLICY tenants_signup_insert ON tenants FOR INSERT WITH CHECK (true)")

    # --- customers (cliente final, global entre lojas) ---
    op.execute(
        """
        CREATE POLICY customers_self ON customers
        FOR SELECT USING (id = app_current_customer());
        """
    )
    op.execute(
        """
        CREATE POLICY customers_self_update ON customers
        FOR UPDATE USING (id = app_current_customer())
        WITH CHECK (id = app_current_customer());
        """
    )
    op.execute("CREATE POLICY customers_signup_insert ON customers FOR INSERT WITH CHECK (true)")
    # A loja precisa ver quem carimbou.
    op.execute(
        """
        CREATE POLICY customers_visible_to_tenant ON customers
        FOR SELECT USING (
            app_current_tenant() IS NOT NULL
            AND EXISTS (
                SELECT 1 FROM customer_cards cc
                WHERE cc.customer_id = customers.id
                  AND cc.tenant_id = app_current_tenant()
            )
        );
        """
    )

    # --- Adesao publica: o QR do cartao e feito pra ser lido por qualquer um.
    op.execute(
        """
        CREATE POLICY card_template_versions_public_enrollment ON card_template_versions
        FOR SELECT USING (status = 'published' AND enrollment_code IS NOT NULL);
        """
    )

    # --- App do cliente: enxerga so os proprios cartoes e carimbos ---
    op.execute(
        """
        CREATE POLICY customer_cards_owner ON customer_cards
        FOR SELECT USING (customer_id = app_current_customer());
        """
    )
    op.execute(
        """
        CREATE POLICY customer_cards_enroll ON customer_cards
        FOR INSERT WITH CHECK (customer_id = app_current_customer());
        """
    )
    op.execute(
        """
        CREATE POLICY stamp_events_owner ON stamp_events
        FOR SELECT USING (
            app_current_customer() IS NOT NULL
            AND EXISTS (
                SELECT 1 FROM customer_cards cc
                WHERE cc.id = stamp_events.card_id
                  AND cc.customer_id = app_current_customer()
            )
        );
        """
    )
    op.execute(
        """
        CREATE POLICY redemptions_owner ON redemptions
        FOR SELECT USING (
            app_current_customer() IS NOT NULL
            AND EXISTS (
                SELECT 1 FROM customer_cards cc
                WHERE cc.id = redemptions.card_id
                  AND cc.customer_id = app_current_customer()
            )
        );
        """
    )

    # --- Ledger append-only ---
    # Estorno e INSERT com delta negativo. Nem bug de ORM nem DBA distraido
    # apagam historico de carimbo.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION stamp_events_append_only()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION
                'stamp_events e append-only: use um novo evento com delta negativo';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_stamp_events_append_only
        BEFORE UPDATE OR DELETE ON stamp_events
        FOR EACH ROW EXECUTE FUNCTION stamp_events_append_only();
        """
    )

    # --- Versao publicada e congelada ---
    op.execute(
        """
        CREATE OR REPLACE FUNCTION card_template_versions_freeze_published()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status = 'published' THEN
                IF NEW.status = 'archived'
                   AND NEW.design IS NOT DISTINCT FROM OLD.design
                   AND NEW.rules IS NOT DISTINCT FROM OLD.rules
                   AND NEW.stamp_goal = OLD.stamp_goal THEN
                    RETURN NEW;
                END IF;
                RAISE EXCEPTION 'versao publicada e imutavel: crie uma nova versao';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_card_template_versions_freeze_published
        BEFORE UPDATE ON card_template_versions
        FOR EACH ROW EXECUTE FUNCTION card_template_versions_freeze_published();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_card_template_versions_freeze_published ON card_template_versions")
    op.execute("DROP FUNCTION IF EXISTS card_template_versions_freeze_published()")
    op.execute("DROP TRIGGER IF EXISTS trg_stamp_events_append_only ON stamp_events")
    op.execute("DROP FUNCTION IF EXISTS stamp_events_append_only()")

    for policy, table in (
        ("redemptions_owner", "redemptions"),
        ("stamp_events_owner", "stamp_events"),
        ("customer_cards_enroll", "customer_cards"),
        ("customer_cards_owner", "customer_cards"),
        ("card_template_versions_public_enrollment", "card_template_versions"),
        ("customers_visible_to_tenant", "customers"),
        ("customers_signup_insert", "customers"),
        ("customers_self_update", "customers"),
        ("customers_self", "customers"),
        ("tenants_signup_insert", "tenants"),
        ("tenants_self_update", "tenants"),
        ("tenants_self_read", "tenants"),
    ):
        op.execute(f"DROP POLICY IF EXISTS {policy} ON {table}")

    for table in TENANT_SCOPED:
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")

    for table in ALL_RLS:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP FUNCTION IF EXISTS app_current_customer()")
    op.execute("DROP FUNCTION IF EXISTS app_current_tenant()")

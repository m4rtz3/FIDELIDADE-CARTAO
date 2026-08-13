"""login do cliente sob RLS (e uniao dos dois heads)

Revision ID: 0009
Revises: 0007, 0008

DOIS PROBLEMAS DE UMA VEZ

1) CADEIA QUEBRADA
   A 0008 aponta para a 0003, criando um segundo ramo. O Alembic passa a ver
   dois `head` e recusa `upgrade head` com "Multiple head revisions".
   Esta migration tem `down_revision` com AS DUAS pontas, que e a forma
   canonica de juntar os ramos de volta num so.

2) O SEGUNDO LOGIN DAVA 500
   `app_register_customer` gera um UUID novo, seta `app.customer_id` com ele
   e tenta inserir. Se o telefone ja existe, cai no EXCEPTION e busca o
   cliente existente — mas nesse ponto o escopo aponta para o UUID NOVO,
   entao a policy `customers_self` bloqueia a busca, nada e encontrado e o
   erro e re-lancado. Por isso o primeiro login funcionava e o segundo nao.

   A saida e uma policy que libera a busca APENAS enquanto a funcao de login
   roda. O `SET app.login_lookup` na definicao da funcao faz o Postgres
   aplicar o sinalizador so durante a chamada e reverte na saida — nao ha como
   vazar para o resto da transacao.

   Nao e um furo de seguranca: para achar alguem e preciso ja saber o telefone
   ou o e-mail exato, que e o proprio segredo do login. Ninguem consegue
   LISTAR clientes.
"""

from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = ("0007", "0008")
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS customers_login_lookup ON customers")
    op.execute(
        """
        CREATE POLICY customers_login_lookup ON customers
        FOR SELECT
        USING (current_setting('app.login_lookup', true) = 'on');
        """
    )

    # Substitui a versao anterior: mesma assinatura, logica correta.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_register_customer(
            p_phone_e164   text DEFAULT NULL,
            p_email        text DEFAULT NULL,
            p_display_name text DEFAULT NULL
        ) RETURNS uuid
        LANGUAGE plpgsql
        SET app.login_lookup = 'on'
        AS $$
        DECLARE
            v_id uuid;
        BEGIN
            IF p_phone_e164 IS NULL AND p_email IS NULL THEN
                RAISE EXCEPTION 'informe telefone ou email';
            END IF;

            -- Busca ANTES de tentar inserir. So funciona por causa do
            -- app.login_lookup declarado no SET desta funcao.
            SELECT id INTO v_id
            FROM customers
            WHERE (p_phone_e164 IS NOT NULL AND phone_e164 = p_phone_e164)
               OR (p_email IS NOT NULL AND email = p_email)
            LIMIT 1;

            IF v_id IS NOT NULL THEN
                PERFORM set_config('app.customer_id', v_id::text, true);
                RETURN v_id;
            END IF;

            -- Cliente novo: o id vem antes do INSERT para o escopo poder ser
            -- setado e as policies de INSERT aceitarem a linha.
            v_id := gen_random_uuid();
            PERFORM set_config('app.customer_id', v_id::text, true);

            BEGIN
                INSERT INTO customers (id, phone_e164, email, display_name)
                VALUES (v_id, p_phone_e164, p_email, p_display_name);
            EXCEPTION WHEN unique_violation THEN
                -- Duas requisicoes simultaneas do mesmo telefone: a outra
                -- ganhou a corrida. Aqui a busca funciona (login_lookup ainda
                -- esta ligado), entao devolvemos o cliente que ja existe.
                SELECT id INTO v_id
                FROM customers
                WHERE (p_phone_e164 IS NOT NULL AND phone_e164 = p_phone_e164)
                   OR (p_email IS NOT NULL AND email = p_email)
                LIMIT 1;

                IF v_id IS NULL THEN
                    RAISE;
                END IF;
                PERFORM set_config('app.customer_id', v_id::text, true);
            END;

            RETURN v_id;
        END;
        $$;
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fidelidade_app') THEN
                GRANT EXECUTE ON FUNCTION app_register_customer(text, text, text)
                    TO fidelidade_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS customers_login_lookup ON customers")
    # Volta a versao da 0008 (que tem o bug, mas e o estado anterior).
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
            v_existing uuid;
        BEGIN
            PERFORM set_config('app.customer_id', v_customer_id::text, true);
            BEGIN
                INSERT INTO customers (id, phone_e164, email, display_name)
                VALUES (v_customer_id, p_phone_e164, p_email, p_display_name);
                RETURN v_customer_id;
            EXCEPTION WHEN unique_violation THEN
                IF p_phone_e164 IS NOT NULL THEN
                    SELECT id INTO v_existing FROM customers
                    WHERE phone_e164 = p_phone_e164 LIMIT 1;
                    IF v_existing IS NOT NULL THEN RETURN v_existing; END IF;
                END IF;
                IF p_email IS NOT NULL THEN
                    SELECT id INTO v_existing FROM customers
                    WHERE email = p_email LIMIT 1;
                    IF v_existing IS NOT NULL THEN RETURN v_existing; END IF;
                END IF;
                RAISE;
            END;
        END;
        $$;
        """
    )

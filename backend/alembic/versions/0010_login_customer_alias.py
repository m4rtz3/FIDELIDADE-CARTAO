"""app_login_customer como atalho

Revision ID: 0010
Revises: 0009

POR QUE ISTO EXISTE

O `auth.py` pode chamar a funcao de login por dois nomes, dependendo de qual
versao do arquivo esta no projeto:

    app_register_customer   <- nome historico, corrigido na 0009
    app_login_customer      <- nome mais descritivo, usado em outra versao

Em vez de exigir que o codigo Python seja trocado junto, criamos o segundo
nome como um atalho que delega para o primeiro. Uma logica so, dois nomes —
nao ha risco de as duas divergirem no futuro.

O atalho nao precisa declarar `SET app.login_lookup`: quem faz a busca e a
funcao interna, e o SET dela vale durante a propria execucao.
"""

from __future__ import annotations

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_login_customer(
            p_phone_e164   text DEFAULT NULL,
            p_email        text DEFAULT NULL,
            p_display_name text DEFAULT NULL
        ) RETURNS uuid
        LANGUAGE sql AS $$
            SELECT app_register_customer(p_phone_e164, p_email, p_display_name)
        $$;
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fidelidade_app') THEN
                GRANT EXECUTE ON FUNCTION app_login_customer(text, text, text)
                    TO fidelidade_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_login_customer(text, text, text)")

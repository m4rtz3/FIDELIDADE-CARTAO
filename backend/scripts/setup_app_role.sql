-- Cria a role que a aplicacao usa em runtime.
--
-- POR QUE ISSO EXISTE
-- O Postgres ignora policies de RLS para superuser, e `FORCE ROW LEVEL
-- SECURITY` so estende as policies ao DONO das tabelas — nao a um superuser.
-- A imagem oficial do Postgres cria o POSTGRES_USER como superuser, entao se a
-- aplicacao conectar com ele, todo o isolamento multi-tenant do banco vira
-- decoracao: sobra so a checagem da camada de aplicacao.
--
-- Separando os papeis:
--   fidelidade      -> dono das tabelas, roda as migrations (precisa de DDL)
--   fidelidade_app  -> a aplicacao, NOSUPERUSER NOBYPASSRLS, sofre RLS
--
-- COMO RODAR (depois de `alembic upgrade head`):
--   docker compose exec -T db psql -U fidelidade -d fidelidade < scripts/setup_app_role.sql

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fidelidade_app') THEN
        CREATE ROLE fidelidade_app LOGIN PASSWORD 'fidelidade_app'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    ELSE
        -- Garante os atributos mesmo se a role ja existir de uma execucao antiga.
        ALTER ROLE fidelidade_app NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$$;

GRANT CONNECT ON DATABASE fidelidade TO fidelidade_app;
GRANT USAGE ON SCHEMA public TO fidelidade_app;

-- Apenas DML. Sem DDL: quem cria e altera tabela e o dono, via Alembic.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO fidelidade_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO fidelidade_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO fidelidade_app;

-- Tabelas e funcoes criadas por migrations futuras ja nascem com os grants.
ALTER DEFAULT PRIVILEGES FOR ROLE fidelidade IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO fidelidade_app;
ALTER DEFAULT PRIVILEGES FOR ROLE fidelidade IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO fidelidade_app;
ALTER DEFAULT PRIVILEGES FOR ROLE fidelidade IN SCHEMA public
    GRANT EXECUTE ON FUNCTIONS TO fidelidade_app;

COMMIT;

-- Conferencia: as duas colunas precisam vir 'f'.
SELECT rolname, rolsuper, rolbypassrls
FROM pg_roles
WHERE rolname = 'fidelidade_app';

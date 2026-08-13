.PHONY: setup db migrate api front test clean

setup:          ## Instala tudo do zero
	cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
	cp -n backend/.env.example backend/.env || true
	npm install

db:             ## Sobe o Postgres
	cd backend && docker compose up -d db

migrate:        ## Migrations + role restrita da aplicacao
	cd backend && . .venv/bin/activate && alembic upgrade head
	cd backend && docker compose exec -T db psql -U fidelidade -d fidelidade < scripts/setup_app_role.sql

api:            ## Sobe a API em :8080
	cd backend && . .venv/bin/activate && uvicorn app.main:app --reload --port 8080

front:          ## Sobe os dois apps (:5173 painel, :5174 cliente)
	npm run dev:merchant & npm run dev:customer

test:           ## Roda tudo (a API precisa estar no ar para o e2e)
	cd backend && . .venv/bin/activate && python -m scripts.test_validacoes && python -m scripts.test_isolation && python -m scripts.test_e2e
	npm run typecheck
	npm run test:renderer

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf apps/*/dist

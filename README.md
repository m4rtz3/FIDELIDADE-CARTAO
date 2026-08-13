# Plataforma de Cartão Fidelidade

Monorepo. Lojas (CNPJ) desenham cartões fidelidade num editor tipo Canvas, publicam, e os clientes acumulam selos via QR.

```
backend/                 FastAPI + SQLAlchemy 2.0 async + PostgreSQL 16
packages/card-renderer/  Schema do design + renderer SVG (compartilhado)
apps/merchant/           Painel da loja — React + Tailwind + Vite
apps/customer/           App do cliente (PWA) — React + Tailwind + Vite
```

## Rodar

```bash
# Banco + API
cd backend
docker compose up -d db
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
docker compose exec -T db psql -U fidelidade -d fidelidade < scripts/setup_app_role.sql
uvicorn app.main:app --reload --port 8080

# Front (na raiz)
npm install
npm run dev:merchant   # http://localhost:5173
npm run dev:customer   # http://localhost:5174
```

No Windows, o PowerShell 5.1 não aceita `&&`, então roda um comando por vez. Tem um `make.ps1` na raiz com as mesmas tarefas do Makefile — o Docker Desktop precisa estar aberto antes do `db`:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\make.ps1 setup
.\make.ps1 db
.\make.ps1 migrate
.\make.ps1 api
```

## Testes

```bash
cd backend
python -m scripts.test_isolation   # 19 verificações de segurança no banco
python -m scripts.test_e2e         # 41 verificações do fluxo (API no ar)
npm run typecheck                  # na raiz, os 3 pacotes TS
```

## Decisões

`packages/card-renderer` desenha o cartão em SVG puro. O editor da loja, a carteira do cliente e o preview de impressão usam o mesmo componente e o mesmo JSON; se fossem dois renderers, teriam divergido na primeira semana. O editor arrasta camadas direto nesse SVG em vez de usar Konva, mesma superfície e mesmo resultado no fim. `schema.ts` e `backend/app/schemas/design.py` são espelhos um do outro — mexeu num, mexe no outro — e o backend valida com Pydantic antes de gravar, então o app do cliente nunca recebe um design que o renderer não sabe desenhar.

Um cartão tem N versões. `draft` é editável, `published` fica congelada por trigger no banco. Se a loja muda de 10 para 15 selos isso cria a próxima versão em vez de editar a existente, então quem já tem cartão continua na regra que aceitou quando aderiu. Um índice parcial garante uma única versão publicada por cartão.

O saldo é derivado, não guardado direto: a verdade é `sum(stamp_events.delta)`. Carimbo nunca é `UPDATE` num contador, é sempre `INSERT` num ledger append-only, com trigger no banco bloqueando `UPDATE` e `DELETE` na tabela. Estorno é só mais um evento, com delta negativo, o que significa que o histórico nunca some.

Isolamento entre lojas é Row Level Security com `FORCE` em toda tabela com dono, não uma checagem no código da aplicação. Existem dois sujeitos de escopo: `app.tenant_id` para o painel e `app.customer_id` para o app do cliente. Se nenhum dos dois estiver setado, nenhuma linha fica visível — um `WHERE` esquecido num repositório vira zero linhas, não um vazamento. O escopo sempre vem do JWT, nunca de parâmetro da requisição, porque se viesse do path bastaria trocar o UUID na URL para acessar a loja de outro dono.

## Os dois modos de carimbo

Configurável por cartão, via `stamp_mode`.

No modo `store_qr` a loja gera um QR depois da compra e o cliente escaneia. É um token aleatório de 256 bits, guardado só como hash SHA-256, com TTL de 120s e consumo atômico (`UPDATE ... WHERE consumed_at IS NULL`). Um QR vira um carimbo, ponto final.

No modo `customer_qr` é o inverso: o cliente mostra um QR que muda a cada 30 segundos (TOTP sobre HMAC-SHA256) e a loja escaneia. Esse é o mais seguro dos dois, porque o código nasce e morre no servidor — um print de tela não vira carimbo depois que expira. O segredo fica amarrado ao cartão específico, então o código do cartão A nunca carimba o cartão B.

Nos dois modos valem as mesmas proteções: cooldown entre carimbos, teto diário, `idempotency_key` única por loja (retry de rede não duplica) e `seq` único por cartão, para que dois carimbos simultâneos colidam no banco em vez de os dois passarem.

## Pendências antes de produção

1. **OTP no login do cliente.** Hoje `/customer/auth/login` emite token só com o telefone — quem souber o número de alguém entra na conta. É a primeira coisa a fechar.
2. ~~Role de banco separada.~~ Resolvido: `scripts/setup_app_role.sql` cria `fidelidade_app` (`NOSUPERUSER NOBYPASSRLS`) e o `.env` já separa a role da aplicação da role dona das tabelas. Rodar o script uma vez, depois das migrations.
3. `JWT_SECRET` de verdade no `.env` — o default atual é só um placeholder.
4. **Upload de imagens.** `ImageLayer.assetId` já existe no schema, mas ainda não há endpoint de upload nem storage. O renderer desenha um placeholder até isso ficar pronto.
5. **Leitor de câmera.** As telas de scan hoje só aceitam o código colado manualmente; falta plugar uma lib de leitura de QR (`html5-qrcode` ou `BarcodeDetector`).
6. Rate limit por IP no login e no `/public/enrollment`.
7. Job de reconciliação rodando `recompute_balance` periodicamente para conferir o cache contra o ledger.
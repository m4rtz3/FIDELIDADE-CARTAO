# Plataforma de Cartão Fidelidade

Monorepo. Lojas (CNPJ) desenham cartões fidelidade num editor tipo Canvas,
publicam, e os clientes acumulam selos via QR.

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

### No Windows (PowerShell)

O PowerShell 5.1 não aceita `&&` — rode um comando por vez. Há um `make.ps1` na
raiz com as mesmas tarefas do Makefile:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\make.ps1 setup
.\make.ps1 db
.\make.ps1 migrate
.\make.ps1 api
```

O Docker Desktop precisa estar aberto antes do `db`.

## Segurança

`backend/SEGURANCA.md` documenta o que está protegido, por qual mecanismo, e o
que falta com o risco de cada item. Vale ler antes de qualquer deploy — há
coisas ali que travam produção de propósito.

## Testes

```bash
cd backend
python -m scripts.test_seguranca   # limites, cabeçalhos, OTP, autorização
python -m scripts.test_isolation   # isolamento entre lojas, no banco
python -m scripts.test_e2e         # 41 verificações do fluxo (API no ar)
npm run typecheck                  # na raiz, os 3 pacotes TS
```

## As decisões que sustentam o resto

**Um renderer, três usos.** `packages/card-renderer` desenha o cartão em SVG
puro. O editor da loja, a carteira do cliente e o preview de impressão usam o
*mesmo* componente e o *mesmo* JSON. Se fossem dois renderers, divergiriam na
primeira semana. O editor arrasta camadas direto nesse SVG em vez de usar
Konva — mesma superfície, mesmo resultado.

`schema.ts` e `backend/app/schemas/design.py` são espelhos. Mexeu num, mexa no
outro; o backend valida com Pydantic antes de gravar, então o app do cliente
nunca recebe um design que o renderer não sabe desenhar.

**Versionar em vez de editar.** Um cartão tem N versões; `draft` é editável,
`published` é congelada por trigger no banco. Mudar de 10 para 15 selos cria a
próxima versão — quem já tem cartão continua na regra que aceitou. Índice
parcial garante uma única versão publicada por cartão.

**Saldo é derivado.** A verdade é `sum(stamp_events.delta)`. Carimbo nunca é
`UPDATE` num contador: é `INSERT` num ledger append-only, com trigger no banco
bloqueando `UPDATE`/`DELETE`. Estorno é evento com delta negativo, então o
histórico nunca some.

**Isolamento no Postgres, não só no código.** Row Level Security com `FORCE`
em toda tabela com dono. Dois sujeitos: `app.tenant_id` (painel) e
`app.customer_id` (app do cliente). Nenhum setado = nenhuma linha visível. Um
`WHERE` esquecido vira zero linhas, não vazamento. O escopo sai sempre do JWT,
nunca de parâmetro da requisição — se viesse do path, trocar o UUID na URL
seria acesso à loja alheia.

## Os dois modos de carimbo

Configurável por cartão (`stamp_mode`).

**`store_qr`** — a loja gera um QR depois da compra, o cliente escaneia.
Token aleatório de 256 bits, guardado só como SHA-256, TTL de 120s, consumo
atômico (`UPDATE ... WHERE consumed_at IS NULL`). Um QR = um carimbo.

**`customer_qr`** — o cliente mostra um QR que muda a cada 30s (TOTP sobre
HMAC-SHA256), a loja escaneia. Mais seguro: o código nasce e morre no
servidor, então print de tela não vira carimbo depois. O segredo é amarrado ao
cartão, então código do cartão A não carimba o cartão B.

Nos dois: cooldown entre carimbos, teto diário, `idempotency_key` única por
loja (retry de rede não duplica) e `seq` único por cartão (dois carimbos
simultâneos colidem no banco em vez de os dois passarem).

## Rotas e o servidor de produção

Os dois apps sincronizam a URL com a tela (`src/lib/rotas.ts`), então o botão
voltar funciona, recarregar mantém o lugar e dá para mandar link de uma tela
específica.

Isso exige **fallback para `index.html`** no servidor: sem ele, dar F5 em
`/balcao` ou abrir `/carimbar/XYZ` direto responde 404, porque não existe
arquivo nesses caminhos. O Vite em desenvolvimento já faz isso sozinho.

    nginx:   location / { try_files $uri $uri/ /index.html; }
    Caddy:   try_files {path} /index.html
    Netlify/Vercel: regra de rewrite  /*  ->  /index.html  (200)

## Manutenção

```bash
# Confere o cache de saldo contra o ledger (rode diariamente em produção)
python -m scripts.reconciliar             # só relata
python -m scripts.reconciliar --corrigir  # relata e corrige
```

O ledger é a fonte da verdade: a correção ajusta o cache, nunca o histórico.
Prêmios já resgatados não são revertidos.

## Pendências antes de produção

1. **Envio real do OTP.** `app/services/otp.py` tem `_enviar()` vazia — o
   código só aparece no log. É o único item que trava usuário real. Ligue um
   provedor (Twilio, Zenvia, AWS SNS).
2. **Recuperação de senha no painel.** Hoje uma loja que esquece a senha
   depende de acesso ao banco.
3. **Storage de imagens em bucket.** Vão para disco local e somem no primeiro
   deploy em container. Troque `assets_dir` por S3 ou GCS.
4. **Rate limit em Redis** ao rodar com vários workers — hoje é em memória, e
   cada worker tem seu contador.

`backend/SEGURANCA.md` tem a lista completa de segurança com o risco de cada
item e o roteiro de deploy.
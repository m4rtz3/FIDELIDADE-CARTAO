# Plataforma de Cartão Fidelidade — Backend

Etapa 1: **modelo de dados + migrations**. FastAPI/SQLAlchemy 2.0 async + PostgreSQL 16.

## Como rodar

```bash
docker compose up -d db
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
python -m scripts.test_isolation   # 19 verificações de segurança
```

## Tabelas

| Tabela | Papel |
|---|---|
| `users` | Quem opera o painel. **Sem `tenant_id`** — a mesma pessoa pode ter vários CNPJs. |
| `tenants` | O estabelecimento (CNPJ). Raiz de todo isolamento. |
| `memberships` | Vínculo user ↔ tenant + papel (`owner`/`admin`/`staff`/`viewer`). |
| `card_templates` | O "cartão" na visão da loja. Só metadados. |
| `card_template_versions` | O conteúdo real: `design` (JSON do Canvas), regras, status. |
| `customers` | Cliente final. Global — um login, cartões de N lojas. |
| `customer_cards` | Instância do cartão na mão do cliente. |
| `stamp_events` | Ledger append-only de carimbos. |
| `stamp_tokens` | Token efêmero de uso único que autoriza 1 carimbo. |
| `redemptions` | Resgate do prêmio. |

## Decisões que valem explicar

**Versionamento em vez de edição.** Um template tem N versões. `draft` é editável;
`published` é congelada por trigger. Isso resolve três requisitos de uma vez:
rascunho, múltiplas versões, e o mais importante — se a loja mudar de 10 para 15
selos, quem já tem cartão continua na regra que aceitou. Índice parcial garante
no banco que só existe uma versão publicada por template.

**Saldo é derivado, não armazenado.** A verdade é `sum(stamp_events.delta)`.
`customer_cards.stamp_balance` é só cache pra listagem. Carimbo nunca é `UPDATE`
num contador — é `INSERT` no ledger. Estorno é um evento com `delta = -1`, então
o histórico nunca some. Trigger no banco bloqueia `UPDATE`/`DELETE` na tabela.

**`seq` único por cartão.** Dois carimbos simultâneos colidem na unique
constraint e um falha, em vez de os dois passarem. Concorrência resolvida pelo
banco, não por lock otimista no app.

**`idempotency_key` única por tenant.** Retry de rede ou atendente clicando duas
vezes não vira carimbo duplicado.

**Token guardado como hash.** `stamp_tokens.token_hash` é o SHA-256. Se o banco
vazar, os QRs em circulação não viram carimbos. Consumo é atômico:
`UPDATE ... WHERE consumed_at IS NULL`.

**Regras em JSONB, não em 40 colunas nullable.** O que é consultado ou validado
com frequência virou coluna (`stamp_goal`, `stamp_mode`, `stamp_cooldown_seconds`,
`card_validity_days`). O resto — valor mínimo por compra, mensagem por quadrado,
bônus, restrição de horário — mora em `rules`.

**Design do Canvas em JSONB.** Schema declarativo próprio, não o serialize do
Konva. O mesmo JSON precisa renderizar no editor, no app do cliente e no
preview/PDF.

## Isolamento (RLS)

O filtro por tenant não vive só no repositório — vive no Postgres. Toda tabela
com dono tem Row Level Security com `FORCE`, e as policies leem dois settings de
transação:

- `app.tenant_id` → painel da loja
- `app.customer_id` → app do cliente final

Nenhum dos dois setado = nenhuma linha visível (*fail closed*). Um `WHERE`
esquecido num repositório vira zero linhas, não vazamento. Use
`set_tenant_scope()` em `app/db/session.py`; o `is_local=true` faz o valor morrer
no fim da transação, então não vaza para a próxima requisição que pegar a mesma
conexão do pool.

O QR de adesão é público de propósito: existe uma policy que permite `SELECT` de
versões `published` com `enrollment_code`, senão ninguém conseguiria aderir.

**Cadastro:** com `FORCE RLS`, `INSERT ... RETURNING id` falha em `tenants` e
`customers` — o Postgres aplica a policy de `SELECT` na linha retornada, e no
signup ainda não existe escopo. Por isso o cadastro passa por
`app_signup_tenant()` e `app_register_customer()`, que geram o UUID antes,
setam o escopo e só então inserem.

### Duas roles, e isso não é opcional

O Postgres **ignora policies de RLS para superuser**, e `FORCE` só estende as
policies ao dono das tabelas. A imagem oficial do Postgres cria o `POSTGRES_USER`
como superuser — então conectar a aplicação com ele desliga todo o isolamento do
banco na prática.

    fidelidade      dono das tabelas, roda as migrations (precisa de DDL)
    fidelidade_app  a aplicacao: NOSUPERUSER NOBYPASSRLS, sofre RLS

Depois de `alembic upgrade head`, rode uma vez:

    docker compose exec -T db psql -U fidelidade -d fidelidade < scripts/setup_app_role.sql

O `.env` já vem com as duas URLs separadas: `DATABASE_URL` (app, restrita) e
`DATABASE_URL_SYNC` (dona, para o Alembic).

Como saber se está certo: `scripts/test_isolation.py` conecta com a role da
aplicação de propósito. Se ele falhar nas checagens de isolamento mas o
`test_e2e.py` passar, é exatamente este o problema — a aplicação está
conectando com uma role que ignora RLS.

## Validação de cadastro

**CNPJ.** Duas camadas. Offline: dígitos verificadores, incluindo o formato
alfanumérico vigente desde julho/2026 (12 primeiras posições aceitam letras,
os 2 DVs seguem numéricos). Online: consulta a BrasilAPI, que espelha a Receita.

O que acontece em cada caso:

| Situação | Cadastro | Registro |
|---|---|---|
| DV inválido | bloqueia | — (nem consulta a rede) |
| CNPJ não existe na Receita | bloqueia | — |
| Baixada / inapta / suspensa / nula | bloqueia | — |
| Ativa | libera | `cnpj_status = verificado` |
| API fora do ar ou rate limit | **libera** | `cnpj_status = nao_verificado` |

A última linha é a decisão que importa: travar cadastro porque um serviço de
terceiro caiu significa parar de vender. Em vez disso o tenant entra marcado, e
há índice parcial em `tenants` para achar os não verificados e revisar depois.

A razão social vem da Receita e preenche o campo sozinha — digitar à mão é
fonte garantida de divergência.

**Senha.** Mínimo 10 caracteres, com minúscula, maiúscula, número e especial.
Além disso rejeita: senhas comuns, sequências (`1234`, `abcd`, `qwerty`),
repetição de caractere, e — o que mais importa na prática — qualquer senha que
compartilhe 5+ caracteres seguidos com o e-mail, o nome da loja ou a raiz do
CNPJ. São justamente os palpites que um atacante tenta antes da força bruta.

A comparação usa maior trecho comum, não "string contida": `Giovanna@2026` é
barrada para `giovannasouzagomes@gmail.com` mesmo o e-mail inteiro não cabendo
dentro da senha.

`apps/merchant/src/lib/validacao.ts` espelha as duas regras para dar feedback ao
vivo. É feedback, não barreira — o servidor decide. Se mexer numa, mexa na outra.

## Upload de imagens

Formatos: PNG, JPEG, GIF, WEBP e SVG. Limite de 2 MB e 4000px de lado.

**A extensao e o content-type do navegador sao ignorados.** Quem decide o
formato sao os magic bytes do arquivo — um `.php` renomeado para `.png` e
rejeitado.

**SVG e codigo, nao imagem.** Um `.svg` pode carregar `<script>`, handlers
`onload`, `<foreignObject>` com HTML e `<!ENTITY>` para XXE. Servido do mesmo
dominio, isso e XSS com a sessao da loja. Todo SVG passa por sanitizacao antes
de tocar o disco, e o que sobrar suspeito faz o arquivo ser rejeitado em vez de
"quase limpo". A rota que serve manda `Content-Security-Policy` com `sandbox` e
`X-Content-Type-Options: nosniff` como segunda barreira.

O nome do arquivo enviado nunca vira caminho no disco: e sempre
`<uuid>.<ext>` derivado do tipo detectado (path traversal).

**Sobre a policy de leitura publica**: `assets_public_read` tem
`USING (app_current_tenant() IS NULL)`. Sem essa condicao, a policy seria
permissiva tambem numa sessao de loja, e a loja B veria a biblioteca de imagens
da loja A na listagem do painel. So a rota publica — que roda sem escopo — le
qualquer asset.

Em producao, troque `assets_dir` por um bucket: disco local nao sobrevive a
deploy em container.

## Cobertura do `test_isolation.py`

Loja X não lê / altera / apaga dados da loja Y mesmo com o UUID em mãos, nem
forja `tenant_id` em `INSERT`; sem escopo nada vaza; `stamp_events` não aceita
`UPDATE`/`DELETE` mas aceita estorno; `idempotency_key` e `seq` duplicados são
rejeitados; versão publicada não muda de regra mas pode ser arquivada; cliente vê
só os próprios cartões; QR de adesão é legível publicamente.

## Próximos passos

2. Auth multi-tenant (JWT com `tenant_id` + role, switch de loja, policies por papel)
3. Editor Canvas em React + Tailwind
4. Fluxo de QR/carimbo (os dois modos, configurável por `stamp_mode`)

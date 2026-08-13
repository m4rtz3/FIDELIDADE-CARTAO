# Segurança

O que está protegido, por qual mecanismo, e o que ainda falta. Rode
`python -m scripts.test_seguranca` para verificar as afirmações abaixo.

---

## O que está resolvido

### Isolamento entre lojas
Row Level Security com `FORCE` em toda tabela com dono. O escopo (`app.tenant_id`)
sai sempre do JWT, nunca de parâmetro da requisição — se viesse do path, trocar o
UUID na URL seria acesso à loja alheia. Um `WHERE` esquecido num repositório vira
zero linhas, não vazamento.

A role da aplicação é `NOSUPERUSER NOBYPASSRLS` e **não é dona das tabelas**:
superuser ignora policies, e `FORCE` só cobre o dono. Sem essa separação todo o
RLS é decoração. `scripts/setup_app_role.sql` cria a role certa.

### Autenticação
- Senhas com Argon2id.
- Política de senha que rejeita as previsíveis: comuns, sequências, repetição, e
  qualquer senha que compartilhe 5+ caracteres com o e-mail, o nome da loja ou a
  raiz do CNPJ — os palpites que vêm antes da força bruta.
- Login do cliente com verificação em duas etapas (OTP). **Obrigatório em
  produção**, mesmo que `OTP_ENABLED=false` — variável esquecida não abre a porta.
- Mesma resposta para e-mail que existe e que não existe (sem enumeração).
- JWT com `aud` separado: token de loja não abre a carteira do cliente, e
  vice-versa.

### Limites de tentativa
Sem eles, o código de 8 dígitos do cliente cai em minutos.

| Rota | Limite | Por quê |
|---|---|---|
| Login do painel | 10 / 5 min | força bruta de senha |
| Login do cliente | 10 / 5 min | varredura de faixas de telefone |
| Carimbo | 20 / 1 min | adivinhação do código dentro da janela |
| Cadastro | 5 / 1 h | spam e abuso da cota da Receita |
| Adesão | 20 / 5 min | mapeamento de quais lojas existem |

A chave do login junta IP **e** e-mail: só o IP prenderia um escritório inteiro,
só o e-mail deixaria o atacante variar o alvo.

### Integridade dos carimbos
- Ledger append-only, com trigger no banco bloqueando `UPDATE` e `DELETE`.
  Estorno é evento com delta negativo — histórico nunca some.
- `seq` único por cartão: dois carimbos simultâneos colidem no banco.
- `idempotency_key` única por loja: retry de rede não duplica.
- Tokens guardados como hash, uso único, consumo atômico.
- Versão publicada é imutável: mudar regra exige nova versão, e quem já tem
  cartão continua na que aceitou.

### Upload de imagens
Formato decidido pelos bytes, não pela extensão. SVG passa por sanitização
(script, handlers, `foreignObject`, XXE, URL externa) e é rejeitado se sobrar
qualquer vestígio. Nome no disco é sempre `<uuid>.<ext>` — sem path traversal.

### Configuração
A aplicação **recusa subir em produção** com: `JWT_SECRET` de exemplo ou curto,
consulta de CNPJ desligada, CORS com localhost, senha de banco de exemplo, ou
URLs em HTTP. Falhar no boot é barulhento de propósito.

Cabeçalhos em toda resposta: `nosniff`, `DENY`, `no-referrer`, CSP restritivo,
e HSTS **só em produção** (em desenvolvimento travaria o localhost em HTTPS).

---

## O que falta, e o risco de cada um

### 1. Envio real do OTP — bloqueante
`app/services/otp.py` tem a função `_enviar()` vazia; o código aparece no log.
Ligue um provedor (Twilio, Zenvia, AWS SNS) antes de qualquer usuário real. Fora
de produção o código volta na resposta da API, e a guarda de configuração impede
subir assim sem perceber.

### 2. Tokens no `localStorage` — risco médio
Qualquer XSS no front lê o token e assume a sessão. Cookie `HttpOnly` + `Secure`
+ `SameSite=Lax` resolveria, ao custo de tratar CSRF. Enquanto isso, o CSP e a
sanitização de SVG são o que reduz a chance de XSS existir.

### 3. Sem revogação de sessão — risco médio
O JWT vale até expirar (1 h na loja, 30 dias no cliente). "Sair" só apaga o token
local; um token copiado antes continua valendo. O caminho é uma lista de `jti`
revogados em Redis, ou tokens de curta duração com refresh.

### 4. Rate limit em memória — risco médio ao escalar
Com vários workers, cada um tem seu contador e o limite efetivo multiplica.
Funciona para uma instância; ao escalar, troque `_ARMAZEM` por Redis.

Atenção ao `X-Forwarded-For`: o limite confia nele para funcionar atrás de proxy.
Se o proxy **não** reescrever esse cabeçalho, qualquer um escapa forjando-o.

### 5. Sem recuperação de senha — risco operacional
Não há "esqueci minha senha" no painel. Hoje isso exige acesso ao banco.

### 6. Busca linear no código curto — risco baixo
Quando o atendente digita os 8 dígitos em vez de escanear, o backend testa os
cartões ativos da loja até achar. Cada teste é um HMAC (microssegundos), mas é
O(n). Com o rate limit isso não é vetor de negação de serviço; se um dia pesar,
escanear resolve em O(1) porque o id vem no QR.

### 7. Sem trilha de auditoria administrativa — risco baixo
O ledger registra carimbos e quem os fez, mas não há registro de quem publicou
cartão, convidou usuário ou mudou papel.

### 8. Imagens são públicas — por decisão
Qualquer um com o UUID vê a imagem, sem login. É intencional: elas aparecem em
cartões impressos e no app de qualquer cliente. O que continua isolado é criar,
listar e apagar.

---

## Antes de subir

```bash
# 1. Segredo de verdade
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 2. Role restrita (obrigatória — sem ela o RLS não vale nada)
psql -U fidelidade -d fidelidade < scripts/setup_app_role.sql

# 3. .env de produção
ENVIRONMENT=production
JWT_SECRET=<o gerado acima>
DATABASE_URL=postgresql+asyncpg://fidelidade_app:<senha forte>@host/fidelidade
DATABASE_URL_SYNC=postgresql+psycopg://fidelidade:<senha forte>@host/fidelidade
CORS_ORIGINS=["https://painel.seudominio.com","https://app.seudominio.com"]
CUSTOMER_APP_URL=https://app.seudominio.com
MERCHANT_APP_URL=https://painel.seudominio.com

# 4. Confirme que a aplicação sobe (ela recusa se algo acima estiver errado)
python -c "from app.core.config import get_settings; print(get_settings().validar_para_producao() or 'configuração ok')"

# 5. Suítes
python -m scripts.test_seguranca
python -m scripts.test_isolation
python -m scripts.test_e2e
```

Também: HTTPS obrigatório (a câmera do navegador exige contexto seguro), backup
com teste de restauração, e `pip-audit` / `npm audit` no pipeline.

**Não versione** `scripts/diagnostico_login.py` — ele troca senha sem
autenticação. Está no `.gitignore` por isso.

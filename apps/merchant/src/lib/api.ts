/**
 * Cliente HTTP do painel.
 *
 * Um lugar só toca o token e o erro da API — telas nunca fazem fetch cru,
 * senão cada uma inventa o próprio tratamento de 401.
 */

const BASE = '/api/v1/merchant';
const CHAVE_TOKEN = 'fidelidade.merchant.token';
const CHAVE_LOJA = 'fidelidade.merchant.loja';

export interface Loja {
  id: string;
  trade_name: string;
  slug: string;
  role: 'owner' | 'admin' | 'staff' | 'viewer';
}

export interface RespostaToken {
  access_token: string;
  expires_in: number;
  tenant: Loja | null;
  available_tenants: Loja[];
}

/** Nome tecnico do campo -> como a pessoa o conhece na tela. */
const ROTULOS_DE_CAMPO: Record<string, string> = {
  stamp_goal: 'Quantos selos',
  reward_label: 'Prêmio',
  stamp_cooldown_seconds: 'Intervalo mínimo entre selos',
  card_validity_days: 'Validade do cartão',
  stamp_mode: 'Como carimbar',
  design: 'Design do cartão',
  password: 'Senha',
  cnpj: 'CNPJ',
  email: 'E-mail',
  full_name: 'Seu nome',
  legal_name: 'Razão social',
  trade_name: 'Nome que o cliente vê',
};

export class ErroApi extends Error {
  constructor(
    public readonly codigo: string,
    mensagem: string,
    public readonly status: number,
  ) {
    super(mensagem);
  }
}

export const sessao = {
  token: () => localStorage.getItem(CHAVE_TOKEN),
  loja: (): Loja | null => {
    const bruto = localStorage.getItem(CHAVE_LOJA);
    return bruto ? (JSON.parse(bruto) as Loja) : null;
  },
  salvar(resposta: RespostaToken) {
    localStorage.setItem(CHAVE_TOKEN, resposta.access_token);
    if (resposta.tenant) {
      localStorage.setItem(CHAVE_LOJA, JSON.stringify(resposta.tenant));
    }
  },
  limpar() {
    localStorage.removeItem(CHAVE_TOKEN);
    localStorage.removeItem(CHAVE_LOJA);
  },
};

async function requisitar<T>(
  caminho: string,
  init: RequestInit & { corpo?: unknown } = {},
): Promise<T> {
  const { corpo, ...resto } = init;
  const token = sessao.token();

  const resposta = await fetch(`${BASE}${caminho}`, {
    ...resto,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...resto.headers,
    },
    body: corpo !== undefined ? JSON.stringify(corpo) : undefined,
  });

  if (resposta.status === 401) {
    sessao.limpar();
    window.location.href = '/entrar';
    throw new ErroApi('unauthorized', 'Sessão expirada', 401);
  }

  if (!resposta.ok) {
    let codigo = 'erro';
    let mensagem = 'Não deu para completar a ação.';
    try {
      const corpoErro = await resposta.json();
      const detalhe = corpoErro.detail;
      if (detalhe && typeof detalhe === 'object' && 'code' in detalhe) {
        codigo = detalhe.code;
        mensagem = detalhe.message;
      } else if (Array.isArray(detalhe)) {
        // 422 do FastAPI: detalhe é uma lista com o caminho do campo. Sem
        // traduzir o caminho, a pessoa lê "Input should be greater than 0" e
        // não faz ideia de qual campo está errado.
        mensagem = detalhe
          .map((d: { msg: string; loc?: (string | number)[] }) => {
            const campo = d.loc?.filter((p) => p !== 'body').join('.') ?? '';
            const rotulo = ROTULOS_DE_CAMPO[campo] ?? campo;
            return rotulo ? `${rotulo}: ${d.msg}` : d.msg;
          })
          .join('; ');
        codigo = 'validacao';
      }
    } catch {
      /* resposta sem corpo JSON */
    }
    throw new ErroApi(codigo, mensagem, resposta.status);
  }

  if (resposta.status === 204) return undefined as T;
  return (await resposta.json()) as T;
}

export const api = {
  get: <T,>(caminho: string) => requisitar<T>(caminho),
  post: <T,>(caminho: string, corpo?: unknown) =>
    requisitar<T>(caminho, { method: 'POST', corpo }),
  patch: <T,>(caminho: string, corpo?: unknown) =>
    requisitar<T>(caminho, { method: 'PATCH', corpo }),
};

// -------------------------------------------------------------------------
// Endpoints
// -------------------------------------------------------------------------
export const auth = {
  esqueciSenha: (email: string) =>
    api.post<{ enviado: boolean; codigo_de_teste: string | null }>(
      '/auth/esqueci-senha',
      { email },
    ),
  redefinirSenha: (email: string, codigo: string, novaSenha: string) =>
    api.post<RespostaToken>('/auth/redefinir-senha', {
      email,
      codigo,
      nova_senha: novaSenha,
    }),
  entrar: (email: string, senha: string, tenantId?: string) =>
    api.post<RespostaToken>('/auth/login', {
      email,
      password: senha,
      tenant_id: tenantId ?? null,
    }),
  cadastrar: (dados: {
    email: string;
    full_name: string;
    password: string;
    cnpj: string;
    legal_name: string;
    trade_name: string;
  }) => api.post<RespostaToken>('/auth/signup', dados),
  trocarLoja: (tenantId: string) =>
    api.post<RespostaToken>(`/auth/switch-tenant/${tenantId}`),
};

export interface Versao {
  id: string;
  template_id: string;
  version_no: number;
  status: 'draft' | 'published' | 'archived';
  design: import('@fidelidade/card-renderer').CardDesign;
  stamp_goal: number;
  stamp_mode: 'store_qr' | 'customer_qr' | 'both';
  stamp_cooldown_seconds: number;
  max_stamps_per_day: number | null;
  card_validity_days: number | null;
  reward_label: string;
  rules: Record<string, unknown>;
  enrollment_code: string | null;
  published_at: string | null;
  updated_at: string;
}

export interface Modelo {
  id: string;
  name: string;
  description: string | null;
  archived: boolean;
  created_at: string;
  versions: Versao[];
}

export const modelos = {
  listar: () => api.get<Modelo[]>('/templates'),
  criar: (name: string, description?: string) =>
    api.post<Modelo>('/templates', { name, description: description ?? null }),
  salvarRascunho: (versaoId: string, mudancas: Partial<Versao>) =>
    api.patch<Versao>(`/templates/versions/${versaoId}`, mudancas),
  publicar: (versaoId: string) =>
    api.post<Versao>(`/templates/versions/${versaoId}/publish`),
  duplicar: (versaoId: string) =>
    api.post<Versao>(`/templates/versions/${versaoId}/duplicate`),
  qrAdesao: (versaoId: string) =>
    api.get<{ enrollment_code: string; enrollment_url: string; qr_svg: string }>(
      `/templates/versions/${versaoId}/enrollment-qr`,
    ),
};

export interface ResultadoCarimbo {
  card_id: string;
  stamp_balance: number;
  stamp_goal: number;
  status: string;
  completed: boolean;
  reward_label: string;
  source: string;
  already_applied: boolean;
}

export const carimbo = {
  emitirToken: (cardId?: string) =>
    api.post<{
      token: string;
      codigo: string;
      url: string;
      qr_svg: string;
      expires_at: string;
      expires_in_seconds: number;
    }>('/stamping/tokens', { card_id: cardId ?? null }),
  escanear: (payload: string, idempotencia: string, valorCentavos?: number) =>
    api.post<ResultadoCarimbo>('/stamping/scan', {
      payload,
      idempotency_key: idempotencia,
      purchase_cents: valorCentavos ?? null,
    }),
  manual: (cardId: string, motivo?: string) =>
    api.post<ResultadoCarimbo>(
      `/stamping/cards/${cardId}/manual${motivo ? `?reason=${encodeURIComponent(motivo)}` : ''}`,
    ),
  resgatar: (cardId: string) =>
    api.post<{ card_id: string; reward_label: string; redeemed: boolean }>(
      `/stamping/cards/${cardId}/redeem`,
    ),
  consultar: (cardId: string) =>
    api.get<{
      card_id: string;
      status: string;
      stamp_balance: number;
      stamp_goal: number;
      reward_label: string;
    }>(`/stamping/cards/${cardId}`),
};

// -------------------------------------------------------------------------
// Imagens (assets)
// -------------------------------------------------------------------------
export interface Asset {
  id: string;
  original_name: string;
  content_type: string;
  size_bytes: number;
  width: number | null;
  height: number | null;
  created_at: string;
}

/** URL pública da imagem. É o que o renderer usa em resolveAsset. */
export function urlDoAsset(assetId: string): string {
  return `/api/v1/public/assets/${assetId}`;
}

export const imagens = {
  listar: () => api.get<Asset[]>('/assets'),

  enviar: async (arquivo: File): Promise<Asset> => {
    // FormData não leva Content-Type manual: o browser precisa gerar o
    // boundary do multipart sozinho.
    const corpo = new FormData();
    corpo.append('file', arquivo);

    const resposta = await fetch('/api/v1/merchant/assets', {
      method: 'POST',
      headers: { Authorization: `Bearer ${sessao.token()}` },
      body: corpo,
    });

    if (!resposta.ok) {
      let mensagem = 'Não deu para enviar a imagem.';
      let codigo = 'erro';
      try {
        const detalhe = (await resposta.json()).detail;
        if (detalhe && typeof detalhe === 'object' && 'code' in detalhe) {
          codigo = detalhe.code;
          mensagem = detalhe.message;
        }
      } catch {
        /* sem corpo JSON */
      }
      throw new ErroApi(codigo, mensagem, resposta.status);
    }
    return (await resposta.json()) as Asset;
  },

  remover: async (assetId: string): Promise<void> => {
    const resposta = await fetch(`/api/v1/merchant/assets/${assetId}`, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${sessao.token()}` },
    });
    if (!resposta.ok) throw new ErroApi('erro', 'Não deu para remover.', resposta.status);
  },
};
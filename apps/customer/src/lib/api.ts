/** Cliente HTTP do app do cliente final. */

import type { CardDesign } from '@fidelidade/card-renderer';

export { novoId } from './id';

const BASE = '/api/v1';
const CHAVE_TOKEN = 'fidelidade.customer.token';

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
  salvar: (token: string) => localStorage.setItem(CHAVE_TOKEN, token),
  limpar: () => localStorage.removeItem(CHAVE_TOKEN),
};

async function requisitar<T>(caminho: string, init: RequestInit & { corpo?: unknown } = {}): Promise<T> {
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
    window.location.reload();
    throw new ErroApi('unauthorized', 'Sessão expirada', 401);
  }

  if (!resposta.ok) {
    let codigo = 'erro';
    let mensagem = 'Não deu para completar a ação.';
    try {
      const detalhe = (await resposta.json()).detail;
      if (detalhe && typeof detalhe === 'object' && 'code' in detalhe) {
        codigo = detalhe.code;
        mensagem = detalhe.message;
      } else if (Array.isArray(detalhe)) {
        mensagem = detalhe.map((d: { msg: string }) => d.msg).join('; ');
      }
    } catch { /* sem corpo JSON */ }
    throw new ErroApi(codigo, mensagem, resposta.status);
  }
  return (await resposta.json()) as T;
}

/** URL pública da imagem — a mesma que o painel usa. */
export function urlDoAsset(assetId: string): string {
  return `/api/v1/public/assets/${assetId}`;
}

export interface Cartao {
  id: string;
  status: 'active' | 'completed' | 'redeemed' | 'expired';
  stamp_balance: number;
  stamp_goal: number;
  reward_label: string;
  tenant_name: string;
  design: CardDesign;
  stamp_mode: 'store_qr' | 'customer_qr' | 'both';
  expires_at: string | null;
  last_stamped_at: string | null;
}

export interface EventoCarimbo {
  seq: number;
  delta: number;
  source: string;
  created_at: string;
}

export interface CartaoDetalhado extends Cartao {
  events: EventoCarimbo[];
}

export const api = {
  /** Primeira etapa: pede o codigo de verificacao. */
  solicitarCodigo: (telefone: string) =>
    requisitar<{
      enviado: boolean;
      validade_segundos: number;
      // So vem fora de producao — em producao o codigo chega por SMS.
      codigo_de_teste: string | null;
    }>('/customer/auth/otp', {
      method: 'POST',
      corpo: { phone_e164: telefone },
    }),

  /** Segunda etapa: troca o codigo por uma sessao. */
  entrar: (telefone: string, codigo?: string, nome?: string) =>
    requisitar<{ access_token: string }>('/customer/auth/login', {
      method: 'POST',
      corpo: {
        phone_e164: telefone,
        display_name: nome ?? null,
        codigo: codigo ?? null,
      },
    }),

  previa: (codigo: string) =>
    requisitar<{
      enrollment_code: string;
      tenant_name: string;
      reward_label: string;
      stamp_goal: number;
      design: CardDesign;
      terms: string | null;
    }>(`/public/enrollment/${codigo}`),

  aderir: (codigo: string) =>
    requisitar<Cartao>('/customer/wallet/enroll', {
      method: 'POST',
      corpo: { enrollment_code: codigo },
    }),

  carteira: () => requisitar<Cartao[]>('/customer/wallet/cards'),

  cartao: (id: string) => requisitar<CartaoDetalhado>(`/customer/wallet/cards/${id}`),

  codigoRotativo: (id: string) =>
    requisitar<{
      payload: string;
      qr_svg: string;
      code: string;
      period_seconds: number;
      expires_in_seconds: number;
    }>(`/customer/wallet/cards/${id}/rotating-code`),

  carimbar: (id: string, token: string, idempotencia: string) =>
    requisitar<{
      stamp_balance: number;
      stamp_goal: number;
      completed: boolean;
      reward_label: string;
      already_applied: boolean;
    }>(`/customer/wallet/cards/${id}/stamp`, {
      method: 'POST',
      corpo: { token, idempotency_key: idempotencia },
    }),
};
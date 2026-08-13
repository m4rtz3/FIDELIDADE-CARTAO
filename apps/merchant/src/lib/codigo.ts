/**
 * Extrai o codigo util de qualquer coisa que a pessoa cole no campo.
 *
 * Os QRs carregam URL (camera de celular so abre link), mas a pessoa pode
 * colar a URL inteira, so o codigo, ou — como acontece bastante — o QR
 * ERRADO. Distinguir os tres da um erro util em vez de "QR invalido".
 */
export type TipoDeCodigo =
  | 'token-loja'
  | 'codigo-cliente'
  | 'adesao'
  | 'ambiguo'      // 10 caracteres: pode ser adesao OU token de carimbo
  | 'desconhecido';

export function analisarCodigo(texto: string): { tipo: TipoDeCodigo; valor: string } {
  const bruto = (texto || '').trim();
  if (!bruto) return { tipo: 'desconhecido', valor: '' };

  // URL: pega o ultimo segmento do caminho
  let alvo = bruto;
  if (/^https?:\/\//i.test(bruto)) {
    try {
      const u = new URL(bruto);
      const partes = u.pathname.split('/').filter(Boolean);
      if (partes[0] === 'aderir') return { tipo: 'adesao', valor: partes[1] ?? '' };
      alvo = decodeURIComponent(partes[partes.length - 1] ?? '');
    } catch {
      return { tipo: 'desconhecido', valor: bruto };
    }
  }

  if (alvo.startsWith('FC1.')) return { tipo: 'codigo-cliente', valor: alvo };

  // Codigo rotativo do cliente na forma curta: 8 digitos, so numeros.
  // O alfabeto dos outros codigos nao tem 0 nem 1, entao "30555235" nunca
  // seria um deles — da para distinguir com seguranca.
  const soDigitos = alvo.replace(/[-\s]/g, '');
  if (/^\d{6,10}$/.test(soDigitos)) {
    return { tipo: 'codigo-cliente', valor: soDigitos };
  }

  // O token do balcao e mostrado formatado (ABCDE-FGHIJ) para ser digitavel.
  // Aceitamos com ou sem hifen, em qualquer caixa.
  const semHifen = alvo.replace(/-/g, '').toUpperCase();
  if (/^[A-HJ-NP-Z2-9]{10}$/.test(semHifen)) {
    // Codigo de adesao e token de carimbo tem o MESMO formato — 10 caracteres
    // do mesmo alfabeto. Nao da para distinguir olhando, entao devolvemos
    // 'ambiguo' e quem chama decide pelo contexto da tela.
    return { tipo: 'ambiguo', valor: semHifen };
  }
  if (/^[A-HJ-NP-Z2-9]{4,12}$/.test(semHifen)) {
    return { tipo: 'ambiguo', valor: semHifen };
  }
  return { tipo: 'token-loja', valor: alvo };
}
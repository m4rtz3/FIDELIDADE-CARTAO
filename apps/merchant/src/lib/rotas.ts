/**
 * Rotas do painel.
 *
 * O app navega por estado, não por router — são poucas telas. Mas sem
 * sincronizar a URL, o endereço ficava preso em `/entrar` enquanto você
 * navegava para Cartões, Balcão e editor. Isso quebra três coisas que as
 * pessoas esperam de um site: o botão voltar, recarregar a página no lugar
 * onde estava, e mandar um link para alguém.
 *
 * Aqui a URL é a fonte da verdade: cada tela tem um caminho, o `history`
 * acompanha a navegação, e voltar/avançar do navegador funcionam.
 */

export type Tela =
  | { nome: 'entrar' }
  | { nome: 'cartoes' }
  | { nome: 'balcao' }
  | { nome: 'editor'; versaoId: string }
  | { nome: 'qr'; versaoId: string }
  | { nome: 'carimbar'; payload: string };

/** Caminho correspondente a cada tela. */
export function caminhoDaTela(tela: Tela): string {
  switch (tela.nome) {
    case 'entrar':
      return '/entrar';
    case 'cartoes':
      return '/cartoes';
    case 'balcao':
      return '/balcao';
    case 'editor':
      return `/cartoes/${tela.versaoId}/editar`;
    case 'qr':
      return `/cartoes/${tela.versaoId}/qr`;
    case 'carimbar':
      return `/carimbar/${encodeURIComponent(tela.payload)}`;
  }
}

/** Tela correspondente ao caminho atual do navegador. */
export function telaDoCaminho(caminho: string): Tela {
  const limpo = caminho.replace(/\/+$/, '') || '/';

  const carimbar = limpo.match(/^\/carimbar\/(.+)$/);
  if (carimbar) return { nome: 'carimbar', payload: decodeURIComponent(carimbar[1]) };

  const editar = limpo.match(/^\/cartoes\/([^/]+)\/editar$/);
  if (editar) return { nome: 'editor', versaoId: editar[1] };

  const qr = limpo.match(/^\/cartoes\/([^/]+)\/qr$/);
  if (qr) return { nome: 'qr', versaoId: qr[1] };

  if (limpo === '/balcao') return { nome: 'balcao' };
  if (limpo === '/entrar') return { nome: 'entrar' };
  return { nome: 'cartoes' };
}

/**
 * Navega e empurra o endereço no histórico.
 *
 * `substituir` troca a entrada atual em vez de criar uma nova — usado quando
 * a mudança não é uma navegação de verdade (sair de uma tela de erro, por
 * exemplo), para o botão voltar não ficar preso num laço.
 */
export function irPara(tela: Tela, substituir = false): void {
  const caminho = caminhoDaTela(tela);
  if (window.location.pathname === caminho) return;
  if (substituir) window.history.replaceState(null, '', caminho);
  else window.history.pushState(null, '', caminho);
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { CardRenderer } from '@fidelidade/card-renderer';
import { api, ErroApi, urlDoAsset, type CartaoDetalhado } from '../lib/api';
import { analisarCodigo } from '../lib/codigo';
import { novoId } from '../lib/id';

/**
 * O cartão aberto. É a tela que o cliente mostra no balcão, então tudo que
 * importa cabe acima da dobra: o cartão, o saldo e o botão de carimbar.
 */
export function Cartao({ cartaoId, aoVoltar }: { cartaoId: string; aoVoltar: () => void }) {
  const [cartao, setCartao] = useState<CartaoDetalhado | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [modoCarimbo, setModoCarimbo] = useState<'nenhum' | 'meuQr' | 'lerQr'>('nenhum');

  const recarregar = async () => {
    try {
      setCartao(await api.cartao(cartaoId));
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para abrir o cartão.');
    }
  };

  useEffect(() => { void recarregar(); }, [cartaoId]);

  if (erro) return <Aviso texto={erro} aoVoltar={aoVoltar} />;
  if (!cartao) return <p className="p-8 text-center text-grafite/50">Carregando…</p>;

  const completo = cartao.stamp_balance >= cartao.stamp_goal;
  const faltam = cartao.stamp_goal - cartao.stamp_balance;

  return (
    <div className="mx-auto max-w-md space-y-5 px-4 py-6">
      <button onClick={aoVoltar} className="text-sm text-tinta underline underline-offset-4">
        ← Meus cartões
      </button>

      <header>
        <p className="font-display text-xs font-extrabold uppercase tracking-[0.2em] text-carimbo">
          {cartao.tenant_name}
        </p>
        <h1 className="font-display text-2xl font-extrabold tracking-tight text-tinta-forte">
          {cartao.reward_label}
        </h1>
      </header>

      <div className="cartela overflow-hidden p-4">
        <CardRenderer
          design={cartao.design}
          stamps={cartao.stamp_balance}
          stampGoal={cartao.stamp_goal}
          resolveAsset={urlDoAsset}
        />
      </div>

      <div className="flex items-baseline justify-between">
        <span className="font-mono text-3xl font-bold text-tinta">
          {cartao.stamp_balance}
          <span className="text-grafite/40"> / {cartao.stamp_goal}</span>
        </span>
        <span className={completo ? 'font-semibold text-completo' : 'text-grafite/60'}>
          {cartao.status === 'redeemed'
            ? 'Prêmio resgatado'
            : completo
              ? 'Pronto para resgatar'
              : `${faltam} ${faltam === 1 ? 'selo' : 'selos'} para o prêmio`}
        </span>
      </div>

      {cartao.status === 'active' && !completo && (
        <div className="grid grid-cols-2 gap-3">
          {(cartao.stamp_mode === 'customer_qr' || cartao.stamp_mode === 'both') && (
            <button onClick={() => setModoCarimbo('meuQr')} className="btn-primario">
              Mostrar meu QR
            </button>
          )}
          {(cartao.stamp_mode === 'store_qr' || cartao.stamp_mode === 'both') && (
            <button onClick={() => setModoCarimbo('lerQr')} className="btn-secundario">
              Ler QR da loja
            </button>
          )}
        </div>
      )}

      {completo && cartao.status !== 'redeemed' && (
        <div className="rounded-xl border-2 border-completo bg-completo/5 p-4 text-center">
          <p className="font-display text-lg font-extrabold text-completo">Cartão completo!</p>
          <p className="mt-1 text-sm text-grafite/70">
            Mostre esta tela no balcão para retirar: {cartao.reward_label}
          </p>
        </div>
      )}

      {modoCarimbo === 'meuQr' && (
        <MeuQr cartaoId={cartao.id} aoFechar={() => { setModoCarimbo('nenhum'); void recarregar(); }} />
      )}
      {modoCarimbo === 'lerQr' && (
        <LerQrDaLoja
          cartaoId={cartao.id}
          aoFechar={() => setModoCarimbo('nenhum')}
          aoCarimbar={() => { setModoCarimbo('nenhum'); void recarregar(); }}
        />
      )}

      {cartao.events.length > 0 && (
        <section>
          <h2 className="rotulo">Histórico</h2>
          <ul className="cartela divide-y divide-papel-borda">
            {cartao.events.map((evento) => (
              <li key={evento.seq} className="flex items-center justify-between px-4 py-2.5 text-sm">
                <span className="font-mono text-grafite/50">#{evento.seq}</span>
                <span>{rotuloOrigem(evento.source)}</span>
                <span className="text-grafite/60">
                  {new Date(evento.created_at).toLocaleDateString('pt-BR')}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** QR rotativo: some e volta a cada 30s, então repolamos antes de expirar. */
function MeuQr({ cartaoId, aoFechar }: { cartaoId: string; aoFechar: () => void }) {
  const [dados, setDados] = useState<{ qr_svg: string; code: string } | null>(null);
  const [restante, setRestante] = useState(0);
  const [erro, setErro] = useState<string | null>(null);
  const [renovando, setRenovando] = useState(false);
  const ativo = useRef(true);

  const buscar = useCallback(async () => {
    try {
      const r = await api.codigoRotativo(cartaoId);
      if (!ativo.current) return;
      setDados({ qr_svg: r.qr_svg, code: r.code });
      setRestante(r.expires_in_seconds);
      setErro(null);
    } catch (e) {
      if (ativo.current) setErro(e instanceof ErroApi ? e.message : 'Não deu para gerar o código.');
    } finally {
      if (ativo.current) setRenovando(false);
    }
  }, [cartaoId]);

  useEffect(() => {
    ativo.current = true;
    void buscar();
    return () => { ativo.current = false; };
  }, [buscar]);

  // Contagem regressiva. Ao chegar em zero, busca o código novo NA HORA — antes
  // isto era um intervalo fixo de 15s, então o contador ficava parado em "0s"
  // esperando o próximo ciclo, às vezes por bastante tempo.
  useEffect(() => {
    if (restante <= 0) {
      setRenovando(true);
      void buscar();
      return;
    }
    const t = setTimeout(() => setRestante((s) => s - 1), 1000);
    return () => clearTimeout(t);
  }, [restante, buscar]);

  return (
    <div className="cartela p-6 text-center">
      <h3 className="font-display font-bold text-tinta-forte">Mostre para o atendente</h3>
      {erro ? (
        <p className="mt-3 text-carimbo">{erro}</p>
      ) : dados ? (
        <>
          <div
            className="my-4 [&_svg]:mx-auto [&_svg]:h-auto [&_svg]:w-full [&_svg]:max-w-[240px]"
            dangerouslySetInnerHTML={{ __html: dados.qr_svg }}
          />
          <p className="font-mono text-2xl font-bold tracking-[0.2em] text-tinta">{dados.code}</p>
          <p className="mt-1 font-mono text-xs text-grafite/50">
            {renovando ? 'gerando novo código…' : `muda em ${Math.max(restante, 0)}s`}
          </p>
        </>
      ) : (
        <p className="py-10 text-grafite/50">Gerando…</p>
      )}
      <button onClick={aoFechar} className="btn-secundario mt-4 w-full">Fechar</button>
    </div>
  );
}

function LerQrDaLoja({
  cartaoId,
  aoFechar,
  aoCarimbar,
}: {
  cartaoId: string;
  aoFechar: () => void;
  aoCarimbar: () => void;
}) {
  const [token, setToken] = useState('');
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const idempotencia = useRef(novoId());

  const enviar = async () => {
    if (!token.trim()) return;

    // A pessoa pode colar a URL inteira, ou o QR errado. Dizer QUAL é o
    // problema evita o "QR invalido" que não ajuda ninguém.
    // 'ambiguo' cai aqui como token de carimbo: nesta tela e o que faz
    // sentido. Se for na verdade um codigo de adesao, o backend recusa e a
    // mensagem dele explica.
    const { tipo, valor } = analisarCodigo(token);
    if (tipo === 'adesao') {
      setErro('Este link é o de adesão, que serve para começar um cartão novo. Peça ao atendente o código de carimbo.');
      return;
    }
    if (tipo === 'codigo-cliente') {
      setErro('Este é o seu próprio código. O atendente é quem escaneia ele — aqui vai o código que a loja gerou.');
      return;
    }

    setOcupado(true);
    setErro(null);
    try {
      await api.carimbar(cartaoId, valor, idempotencia.current);
      idempotencia.current = novoId();
      aoCarimbar();
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para carimbar.');
    } finally {
      setOcupado(false);
    }
  };

  return (
    <div className="cartela space-y-3 p-6">
      <h3 className="font-display font-bold text-tinta-forte">Ler o QR da loja</h3>
      <p className="text-sm text-grafite/60">
        Aponte a câmera para o QR que o atendente gerou, ou cole o código.
      </p>
      <input
        className="campo font-mono text-sm"
        autoFocus
        placeholder="código do QR"
        value={token}
        onChange={(e) => setToken(e.target.value)}
        onKeyDown={(e) => e.key === 'Enter' && void enviar()}
      />
      {erro && <p className="text-sm text-carimbo">{erro}</p>}
      <div className="flex gap-2">
        <button onClick={() => void enviar()} className="btn-primario flex-1" disabled={ocupado || !token}>
          {ocupado ? 'Carimbando…' : 'Carimbar'}
        </button>
        <button onClick={aoFechar} className="btn-secundario">Fechar</button>
      </div>
    </div>
  );
}

function rotuloOrigem(origem: string): string {
  return (
    {
      store_qr: 'QR da loja',
      customer_qr: 'Meu QR',
      manual: 'Carimbo do atendente',
      adjustment: 'Ajuste',
    }[origem] ?? origem
  );
}

function Aviso({ texto, aoVoltar }: { texto: string; aoVoltar: () => void }) {
  return (
    <div className="mx-auto max-w-md px-4 py-10 text-center">
      <p className="text-carimbo">{texto}</p>
      <button onClick={aoVoltar} className="btn-secundario mt-4">Voltar</button>
    </div>
  );
}

export default Cartao;
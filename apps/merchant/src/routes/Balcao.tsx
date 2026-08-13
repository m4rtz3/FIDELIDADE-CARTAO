import { useEffect, useRef, useState } from 'react';
import { carimbo, ErroApi, type ResultadoCarimbo } from '../lib/api';
import { novoId } from '../lib/id';
import { analisarCodigo } from '../lib/codigo';

/**
 * Tela de balcao. Duas colunas porque o atendente usa uma das duas conforme o
 * modo do cartao — e as vezes as duas no mesmo turno.
 */
export function Balcao() {
  const [resultado, setResultado] = useState<ResultadoCarimbo | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  return (
    <div className="space-y-6">
      <header>
        <h2 className="font-display text-2xl font-extrabold tracking-tight text-tinta-forte">Balcão</h2>
        <p className="text-grafite/60">Carimbe a compra do cliente.</p>
      </header>

      {erro && (
        <div className="rounded-lg border border-carimbo/30 bg-carimbo/5 px-4 py-3 text-carimbo">{erro}</div>
      )}
      {resultado && <Recibo resultado={resultado} />}

      <div className="grid gap-6 lg:grid-cols-2">
        <GerarQr aoErro={setErro} />
        <LerQrDoCliente aoResultado={setResultado} aoErro={setErro} />
      </div>
    </div>
  );
}

function GerarQr({ aoErro }: { aoErro: (m: string) => void }) {
  const [qr, setQr] = useState<{ svg: string; codigo: string; segundos: number } | null>(null);
  const [restante, setRestante] = useState(0);

  useEffect(() => {
    if (restante <= 0) return;
    const t = setTimeout(() => setRestante((s) => s - 1), 1000);
    return () => clearTimeout(t);
  }, [restante]);

  const gerar = async () => {
    try {
      const dados = await carimbo.emitirToken();
      setQr({ svg: dados.qr_svg, codigo: dados.codigo, segundos: dados.expires_in_seconds });
      setRestante(dados.expires_in_seconds);
    } catch (e) {
      aoErro(e instanceof ErroApi ? e.message : 'Não deu para gerar o QR.');
    }
  };

  const expirado = restante <= 0;

  return (
    <section className="cartela p-6">
      <h3 className="font-display font-bold text-tinta-forte">Mostrar QR para o cliente</h3>
      <p className="mt-1 text-sm text-grafite/60">
        Gere depois da compra. O cliente escaneia com o app dele.
      </p>

      <div className="mt-4 flex aspect-square items-center justify-center rounded-lg border border-papel-borda bg-white p-4">
        {qr && !expirado ? (
          <div className="w-full">
            <div className="mx-auto w-full max-w-[240px] [&_svg]:h-auto [&_svg]:w-full" dangerouslySetInnerHTML={{ __html: qr.svg }} />
            {/* Codigo digitavel: nem todo cliente consegue escanear na hora —
                celular sem bateria, camera ruim, QR refletindo a luz. */}
            <p className="mt-3 text-center font-mono text-2xl font-bold tracking-[0.15em] text-tinta">
              {qr.codigo}
            </p>
            <p className="mt-1 text-center text-xs text-grafite/50">
              O cliente pode escanear ou digitar este código no app dele.
            </p>
          </div>
        ) : (
          <p className="text-center text-grafite/40">
            {qr ? 'QR expirado. Gere outro.' : 'Nenhum QR gerado.'}
          </p>
        )}
      </div>

      <div className="mt-4 flex items-center justify-between">
        <span className="font-mono text-sm text-grafite/60">
          {qr && !expirado ? `expira em ${restante}s` : '—'}
        </span>
        <button onClick={() => void gerar()} className="btn-primario">
          {qr ? 'Gerar outro' : 'Gerar QR'}
        </button>
      </div>
    </section>
  );
}

function LerQrDoCliente({
  aoResultado,
  aoErro,
}: {
  aoResultado: (r: ResultadoCarimbo) => void;
  aoErro: (m: string) => void;
}) {
  const [payload, setPayload] = useState('');
  const [valor, setValor] = useState('');
  const [ocupado, setOcupado] = useState(false);
  const idempotencia = useRef(novoId());

  const carimbar = async () => {
    if (!payload.trim()) return;

    const { tipo, valor: codigo } = analisarCodigo(payload);
    if (tipo === 'adesao') {
      aoErro('Este é o QR de adesão, impresso no balcão. Peça ao cliente o QR do cartão dele.');
      return;
    }
    // Nesta tela so serve o codigo do CLIENTE, que sempre comeca com FC1.
    // Qualquer coisa curta e o codigo do proprio balcao, colado por engano.
    if (tipo === 'token-loja' || tipo === 'ambiguo') {
      aoErro('Este é o código que você mesma gerou. Aqui vai o código que aparece na tela do cliente.');
      return;
    }

    setOcupado(true);
    try {
      const centavos = valor ? Math.round(Number(valor.replace(',', '.')) * 100) : undefined;
      const r = await carimbo.escanear(codigo, idempotencia.current, centavos);
      aoResultado(r);
      setPayload('');
      setValor('');
      // Chave nova só depois do sucesso: se a rede caiu, o retry usa a mesma
      // e o cliente não leva dois carimbos.
      idempotencia.current = novoId();
    } catch (e) {
      aoErro(e instanceof ErroApi ? e.message : 'Não deu para carimbar.');
    } finally {
      setOcupado(false);
    }
  };

  return (
    <section className="cartela p-6">
      <h3 className="font-display font-bold text-tinta-forte">Ler o QR do cliente</h3>
      <p className="mt-1 text-sm text-grafite/60">
        Aponte o leitor para a tela do cliente ou cole o código.
      </p>

      <div className="mt-4 space-y-3">
        <div>
          <label className="rotulo" htmlFor="payload">Código lido</label>
          <input
            id="payload"
            className="campo font-mono text-sm"
            autoFocus
            placeholder="FC1.…"
            value={payload}
            onChange={(e) => setPayload(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && void carimbar()}
          />
        </div>
        <div>
          <label className="rotulo" htmlFor="valor">Valor da compra (opcional)</label>
          <input
            id="valor"
            className="campo font-mono"
            inputMode="decimal"
            placeholder="15,00"
            value={valor}
            onChange={(e) => setValor(e.target.value)}
          />
        </div>
        <button onClick={() => void carimbar()} className="btn-primario w-full" disabled={ocupado || !payload}>
          {ocupado ? 'Carimbando…' : 'Carimbar'}
        </button>
      </div>
    </section>
  );
}

function Recibo({ resultado }: { resultado: ResultadoCarimbo }) {
  const completo = resultado.completed;
  return (
    <div
      className={`animate-carimbar rounded-xl border-2 px-5 py-4 ${
        completo ? 'border-completo bg-completo/5' : 'border-tinta/30 bg-tinta/5'
      }`}
    >
      <p className="font-display text-lg font-extrabold text-tinta-forte">
        {resultado.already_applied
          ? 'Este carimbo já tinha sido registrado'
          : completo
            ? 'Cartão completo!'
            : 'Carimbo registrado'}
      </p>
      <p className="mt-1 font-mono text-2xl font-bold text-tinta">
        {resultado.stamp_balance} / {resultado.stamp_goal}
      </p>
      {completo && (
        <p className="mt-1 text-completo">Prêmio liberado: {resultado.reward_label}</p>
      )}
    </div>
  );
}

export default Balcao;
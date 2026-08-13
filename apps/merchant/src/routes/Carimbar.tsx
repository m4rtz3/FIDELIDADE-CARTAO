import { useEffect, useRef, useState } from 'react';
import { carimbo, sessao, ErroApi, type ResultadoCarimbo } from '../lib/api';
import { novoId } from '../lib/id';

/**
 * Tela que abre quando o atendente aponta a câmera para o QR do cliente.
 *
 * O QR carrega uma URL para cá com o código embutido, porque câmera de celular
 * só sabe abrir link. Aqui o atendente confere e confirma — não carimbamos
 * automaticamente ao abrir a página: o QR pode ter sido escaneado por engano, e
 * carimbo indevido é chato de desfazer (só estorno, que fica no histórico).
 */
export function Carimbar({
  payload,
  aoSair,
}: {
  payload: string;
  aoSair: () => void;
}) {
  const [resultado, setResultado] = useState<ResultadoCarimbo | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [valor, setValor] = useState('');
  const idempotencia = useRef(novoId());

  const autenticado = Boolean(sessao.token());
  const loja = sessao.loja();

  // O código do cliente é rotativo e expira. Se o atendente demorar, avisamos
  // em vez de deixar ele tentar e levar erro genérico.
  const [segundos, setSegundos] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setSegundos((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, []);

  const carimbar = async () => {
    setOcupado(true);
    setErro(null);
    try {
      const centavos = valor ? Math.round(Number(valor.replace(',', '.')) * 100) : undefined;
      const r = await carimbo.escanear(payload, idempotencia.current, centavos);
      setResultado(r);
      idempotencia.current = novoId();
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para carimbar.');
    } finally {
      setOcupado(false);
    }
  };

  if (!autenticado) {
    return (
      <Moldura>
        <p className="font-display text-lg font-bold text-tinta-forte">
          Entre para carimbar
        </p>
        <p className="mt-1 text-grafite/60">
          Este QR é de um cliente. Faça login no painel da sua loja para
          registrar o carimbo.
        </p>
        <button onClick={aoSair} className="btn-primario mt-4 w-full">
          Ir para o login
        </button>
      </Moldura>
    );
  }

  if (resultado) {
    const completo = resultado.completed;
    return (
      <Moldura>
        <div
          className={`animate-carimbar rounded-xl border-2 p-5 text-center ${
            completo ? 'border-completo bg-completo/5' : 'border-tinta/30 bg-tinta/5'
          }`}
        >
          <p className="font-display text-xl font-extrabold text-tinta-forte">
            {resultado.already_applied
              ? 'Este carimbo já tinha sido registrado'
              : completo
                ? 'Cartão completo!'
                : 'Carimbo registrado'}
          </p>
          <p className="mt-2 font-mono text-4xl font-bold text-tinta">
            {resultado.stamp_balance}
            <span className="text-grafite/40"> / {resultado.stamp_goal}</span>
          </p>
          {completo && (
            <p className="mt-2 text-completo">
              Prêmio liberado: {resultado.reward_label}
            </p>
          )}
        </div>
        <button onClick={aoSair} className="btn-primario mt-4 w-full">
          Concluir
        </button>
      </Moldura>
    );
  }

  return (
    <Moldura>
      <p className="font-display text-xs font-extrabold uppercase tracking-[0.2em] text-carimbo">
        {loja?.trade_name}
      </p>
      <h1 className="font-display text-2xl font-extrabold tracking-tight text-tinta-forte">
        Carimbar cartão
      </h1>
      <p className="mt-1 text-grafite/60">
        Confirme para registrar o carimbo no cartão deste cliente.
      </p>

      {segundos > 60 && (
        <p className="mt-3 rounded-lg bg-papel-sombra/60 px-3 py-2 text-sm text-grafite/70">
          Este código já está na tela há mais de um minuto e pode ter expirado.
          Se der erro, peça ao cliente para mostrar o QR de novo.
        </p>
      )}

      <div className="mt-4">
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

      {erro && <p className="mt-3 text-sm text-carimbo">{erro}</p>}

      <button
        onClick={() => void carimbar()}
        className="btn-primario mt-4 w-full py-3 text-lg"
        disabled={ocupado}
      >
        {ocupado ? 'Carimbando…' : 'Confirmar carimbo'}
      </button>
      <button onClick={aoSair} className="btn-secundario mt-2 w-full">
        Cancelar
      </button>
    </Moldura>
  );
}

function Moldura({ children }: { children: React.ReactNode }) {
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <div className="mb-6">
        <div className="inline-block -rotate-3 rounded border-2 border-carimbo px-3 py-1 font-display text-xs font-extrabold uppercase tracking-[0.2em] text-carimbo">
          Fidelidade
        </div>
      </div>
      <div className="cartela p-6">{children}</div>
    </main>
  );
}

export default Carimbar;

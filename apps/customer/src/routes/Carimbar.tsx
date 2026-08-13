import { useEffect, useState } from 'react';
import { CardRenderer } from '@fidelidade/card-renderer';
import { api, sessao, urlDoAsset, ErroApi, novoId, type Cartao } from '../lib/api';

/**
 * Tela que abre quando o cliente aponta a câmera para o QR gerado pelo balcão.
 *
 * O QR carrega uma URL para cá com o token embutido — câmera de celular só sabe
 * abrir link. O token da loja não diz a qual cartão pertence (o atendente pode
 * gerá-lo antes de saber quem é o cliente), então quem escolhe é o cliente. Com
 * um cartão só, escolhemos por ele.
 */
export function Carimbar({
  token,
  aoSair,
}: {
  token: string;
  aoSair: () => void;
}) {
  const [cartoes, setCartoes] = useState<Cartao[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [resultado, setResultado] = useState<{
    stamp_balance: number;
    stamp_goal: number;
    completed: boolean;
    reward_label: string;
    already_applied: boolean;
  } | null>(null);

  const autenticado = Boolean(sessao.token());

  useEffect(() => {
    if (!autenticado) return;
    api
      .carteira()
      .then((todos) => setCartoes(todos.filter((c) => c.status === 'active')))
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não deu para carregar seus cartões.'));
  }, [autenticado]);

  const carimbar = async (cartaoId: string) => {
    setOcupado(true);
    setErro(null);
    try {
      setResultado(await api.carimbar(cartaoId, token, novoId()));
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para carimbar.');
    } finally {
      setOcupado(false);
    }
  };

  // Um cartão ativo só: não faz sentido pedir para escolher.
  useEffect(() => {
    if (cartoes?.length === 1 && !resultado && !erro && !ocupado) {
      void carimbar(cartoes[0].id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cartoes]);

  if (!autenticado) {
    return (
      <Moldura>
        <p className="font-display text-lg font-bold text-tinta-forte">Entre para carimbar</p>
        <p className="mt-1 text-grafite/60">
          Faça login com seu telefone para registrar este selo no seu cartão.
        </p>
        <button onClick={aoSair} className="btn-primario mt-4 w-full">Entrar</button>
      </Moldura>
    );
  }

  if (resultado) {
    return (
      <Moldura>
        <div
          className={`animate-carimbar rounded-xl border-2 p-5 text-center ${
            resultado.completed ? 'border-completo bg-completo/5' : 'border-tinta/30 bg-tinta/5'
          }`}
        >
          <p className="font-display text-xl font-extrabold text-tinta-forte">
            {resultado.already_applied
              ? 'Este selo já tinha sido registrado'
              : resultado.completed
                ? 'Cartão completo!'
                : 'Selo registrado'}
          </p>
          <p className="mt-2 font-mono text-4xl font-bold text-tinta">
            {resultado.stamp_balance}
            <span className="text-grafite/40"> / {resultado.stamp_goal}</span>
          </p>
          {resultado.completed && (
            <p className="mt-2 text-completo">
              Mostre esta tela no balcão para retirar: {resultado.reward_label}
            </p>
          )}
        </div>
        <button onClick={aoSair} className="btn-primario mt-4 w-full">Ver meus cartões</button>
      </Moldura>
    );
  }

  if (erro) {
    return (
      <Moldura>
        <p className="font-display text-lg font-bold text-tinta-forte">Não deu para carimbar</p>
        <p className="mt-1 text-carimbo">{erro}</p>
        <button onClick={aoSair} className="btn-secundario mt-4 w-full">Voltar</button>
      </Moldura>
    );
  }

  if (!cartoes || ocupado) {
    return (
      <Moldura>
        <p className="text-center text-grafite/50">
          {ocupado ? 'Registrando o selo…' : 'Carregando…'}
        </p>
      </Moldura>
    );
  }

  if (cartoes.length === 0) {
    return (
      <Moldura>
        <p className="font-display text-lg font-bold text-tinta-forte">Nenhum cartão ativo</p>
        <p className="mt-1 text-grafite/60">
          Escaneie primeiro o QR de adesão que fica no balcão para começar seu cartão.
        </p>
        <button onClick={aoSair} className="btn-primario mt-4 w-full">Meus cartões</button>
      </Moldura>
    );
  }

  return (
    <Moldura>
      <p className="font-display text-lg font-bold text-tinta-forte">Em qual cartão?</p>
      <p className="mt-1 text-grafite/60">Escolha o cartão desta loja.</p>
      <ul className="mt-4 space-y-3">
        {cartoes.map((cartao) => (
          <li key={cartao.id}>
            <button
              onClick={() => void carimbar(cartao.id)}
              className="cartela block w-full overflow-hidden text-left transition hover:-translate-y-0.5"
            >
              <div className="p-3">
                <CardRenderer
                  design={cartao.design}
                  stamps={cartao.stamp_balance}
                  stampGoal={cartao.stamp_goal}
                  resolveAsset={urlDoAsset}
                />
              </div>
              <div className="flex items-center justify-between border-t border-papel-borda px-4 py-2.5">
                <span className="font-display font-bold text-tinta-forte">{cartao.tenant_name}</span>
                <span className="font-mono text-sm text-tinta">
                  {cartao.stamp_balance}/{cartao.stamp_goal}
                </span>
              </div>
            </button>
          </li>
        ))}
      </ul>
      <button onClick={aoSair} className="btn-secundario mt-4 w-full">Cancelar</button>
    </Moldura>
  );
}

function Moldura({ children }: { children: React.ReactNode }) {
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <div className="mb-6">
        <div className="inline-block -rotate-3 rounded border-2 border-carimbo px-3 py-1 font-display text-xs font-extrabold uppercase tracking-[0.2em] text-carimbo">
          Meus cartões
        </div>
      </div>
      <div className="cartela p-6">{children}</div>
    </main>
  );
}

export default Carimbar;

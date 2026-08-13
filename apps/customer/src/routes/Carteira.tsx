import { useEffect, useState } from 'react';
import { CardRenderer } from '@fidelidade/card-renderer';
import { api, ErroApi, urlDoAsset, type Cartao } from '../lib/api';

export function Carteira({ aoAbrir, aoAderir }: { aoAbrir: (id: string) => void; aoAderir: () => void }) {
  const [cartoes, setCartoes] = useState<Cartao[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    api
      .carteira()
      .then(setCartoes)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não deu para carregar seus cartões.'));
  }, []);

  if (erro) return <p className="p-8 text-center text-carimbo">{erro}</p>;
  if (!cartoes) return <p className="p-8 text-center text-grafite/50">Carregando…</p>;

  return (
    <div className="mx-auto max-w-md space-y-5 px-4 py-6">
      <header className="flex items-end justify-between">
        <h1 className="font-display text-2xl font-extrabold tracking-tight text-tinta-forte">
          Meus cartões
        </h1>
        <button onClick={aoAderir} className="btn-secundario text-sm">+ Adicionar</button>
      </header>

      {cartoes.length === 0 ? (
        <div className="cartela p-10 text-center">
          <p className="font-display text-lg font-bold text-tinta-forte">Nenhum cartão ainda</p>
          <p className="mt-1 text-grafite/60">
            Escaneie o QR no balcão da loja para começar.
          </p>
          <button onClick={aoAderir} className="btn-primario mt-4">Adicionar cartão</button>
        </div>
      ) : (
        <ul className="space-y-4">
          {cartoes.map((cartao) => (
            <li key={cartao.id}>
              <button
                onClick={() => aoAbrir(cartao.id)}
                className="cartela block w-full overflow-hidden text-left transition hover:-translate-y-0.5"
              >
                <div className="p-4">
                  <CardRenderer
                    design={cartao.design}
                    stamps={cartao.stamp_balance}
                    stampGoal={cartao.stamp_goal}
                    resolveAsset={urlDoAsset}
                  />
                </div>
                <div className="flex items-center justify-between border-t border-papel-borda px-4 py-3">
                  <div>
                    <p className="font-display font-bold text-tinta-forte">{cartao.tenant_name}</p>
                    <p className="text-sm text-grafite/60">{cartao.reward_label}</p>
                  </div>
                  <span className="font-mono text-lg font-bold text-tinta">
                    {cartao.stamp_balance}/{cartao.stamp_goal}
                  </span>
                </div>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default Carteira;

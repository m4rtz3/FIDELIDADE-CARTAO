import { useEffect, useState } from 'react';
import { CardRenderer } from '@fidelidade/card-renderer';
import { modelos, urlDoAsset, ErroApi, type Modelo, type Versao } from '../lib/api';

interface Props {
  aoAbrirEditor: (versao: Versao) => void;
}

export function Cartoes({ aoAbrirEditor }: Props) {
  const [lista, setLista] = useState<Modelo[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [criando, setCriando] = useState(false);
  const [nome, setNome] = useState('');

  const carregar = async () => {
    try {
      setLista(await modelos.listar());
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para carregar os cartões.');
    }
  };

  useEffect(() => { void carregar(); }, []);

  const criar = async () => {
    if (!nome.trim()) return;
    try {
      const novo = await modelos.criar(nome.trim());
      setNome('');
      setCriando(false);
      await carregar();
      aoAbrirEditor(novo.versions[0]);
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para criar o cartão.');
    }
  };

  if (!lista) return <p className="p-8 text-grafite/50">Carregando…</p>;

  return (
    <div className="space-y-6">
      <header className="flex items-end justify-between gap-4">
        <div>
          <h2 className="font-display text-2xl font-extrabold tracking-tight text-tinta-forte">Seus cartões</h2>
          <p className="text-grafite/60">Cada cartão pode ter várias versões. Só uma fica publicada por vez.</p>
        </div>
        <button onClick={() => setCriando(true)} className="btn-primario shrink-0">Novo cartão</button>
      </header>

      {erro && <p className="text-sm text-carimbo">{erro}</p>}

      {criando && (
        <div className="cartela flex gap-2 p-4">
          <input
            className="campo"
            autoFocus
            placeholder="Cartão do café"
            value={nome}
            onChange={(e) => setNome(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && void criar()}
          />
          <button onClick={() => void criar()} className="btn-primario shrink-0">Criar</button>
          <button onClick={() => setCriando(false)} className="btn-secundario shrink-0">Cancelar</button>
        </div>
      )}

      {lista.length === 0 && !criando ? (
        <div className="cartela p-10 text-center">
          <p className="font-display text-lg font-bold text-tinta-forte">Nenhum cartão ainda</p>
          <p className="mt-1 text-grafite/60">Crie o primeiro e desenhe do jeito da sua loja.</p>
          <button onClick={() => setCriando(true)} className="btn-primario mt-4">Criar o primeiro cartão</button>
        </div>
      ) : (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {lista.map((modelo) => {
            const publicada = modelo.versions.find((v) => v.status === 'published');
            const rascunho = modelo.versions.find((v) => v.status === 'draft');
            const mostrar = publicada ?? rascunho ?? modelo.versions[0];
            return (
              <li key={modelo.id} className="cartela overflow-hidden">
                <div className="border-b border-papel-borda bg-papel-sombra/40 p-4">
                  {mostrar && (
                    <CardRenderer
                      design={mostrar.design}
                      stamps={Math.ceil(mostrar.stamp_goal / 3)}
                      stampGoal={mostrar.stamp_goal}
                      resolveAsset={urlDoAsset}
                      watermark={mostrar.status === 'draft' ? 'RASCUNHO' : null}
                    />
                  )}
                </div>
                <div className="space-y-3 p-4">
                  <div>
                    <h3 className="font-display font-bold text-tinta-forte">{modelo.name}</h3>
                    <p className="font-mono text-xs text-grafite/50">
                      {modelo.versions.length} {modelo.versions.length === 1 ? 'versão' : 'versões'}
                      {publicada ? ` · v${publicada.version_no} no ar` : ' · nada publicado'}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {rascunho && (
                      <button onClick={() => aoAbrirEditor(rascunho)} className="btn-primario text-sm">
                        Editar rascunho
                      </button>
                    )}
                    {publicada && !rascunho && (
                      <button
                        onClick={async () => {
                          const nova = await modelos.duplicar(publicada.id);
                          aoAbrirEditor(nova);
                        }}
                        className="btn-secundario text-sm"
                      >
                        Criar nova versão
                      </button>
                    )}
                    {publicada && (
                      <button onClick={() => aoAbrirEditor(publicada)} className="btn-secundario text-sm">
                        Ver QR de adesão
                      </button>
                    )}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export default Cartoes;

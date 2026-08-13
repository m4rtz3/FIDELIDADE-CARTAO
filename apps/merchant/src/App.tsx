import { useCallback, useEffect, useState } from 'react';
import { sessao, modelos, type Versao } from './lib/api';
import { irPara, telaDoCaminho, type Tela } from './lib/rotas';
import Entrar from './routes/Entrar';
import Cartoes from './routes/Cartoes';
import Editor from './routes/Editor';
import Balcao from './routes/Balcao';
import QrAdesao from './routes/QrAdesao';
import Carimbar from './routes/Carimbar';

export default function App() {
  const [autenticado, setAutenticado] = useState(() => Boolean(sessao.token()));
  const [tela, setTela] = useState<Tela>(() => telaDoCaminho(window.location.pathname));
  const [versao, setVersao] = useState<Versao | null>(null);
  const loja = sessao.loja();

  // Botão voltar/avançar do navegador: a URL manda, o estado acompanha.
  useEffect(() => {
    const aoVoltar = () => setTela(telaDoCaminho(window.location.pathname));
    window.addEventListener('popstate', aoVoltar);
    return () => window.removeEventListener('popstate', aoVoltar);
  }, []);

  const navegar = useCallback((destino: Tela, substituir = false) => {
    irPara(destino, substituir);
    setTela(destino);
  }, []);

  // Abrir /cartoes/<id>/editar direto (link colado, F5, favorito) precisa
  // buscar a versão — ela não está em memória como quando se clica na lista.
  useEffect(() => {
    if (tela.nome !== 'editor' && tela.nome !== 'qr') return;
    if (versao?.id === tela.versaoId) return;

    let ativo = true;
    modelos
      .listar()
      .then((lista) => {
        if (!ativo) return;
        const achada = lista.flatMap((m) => m.versions).find((v) => v.id === tela.versaoId);
        if (achada) setVersao(achada);
        else navegar({ nome: 'cartoes' }, true);
      })
      .catch(() => {
        if (ativo) navegar({ nome: 'cartoes' }, true);
      });
    return () => {
      ativo = false;
    };
  }, [tela, versao?.id, navegar]);

  // O QR do cliente abre /carimbar/<payload> — funciona logado ou não.
  if (tela.nome === 'carimbar') {
    return (
      <Carimbar
        payload={tela.payload}
        aoSair={() => navegar({ nome: autenticado ? 'cartoes' : 'entrar' }, true)}
      />
    );
  }

  if (!autenticado) {
    return (
      <Entrar
        aoEntrar={() => {
          setAutenticado(true);
          navegar({ nome: 'cartoes' }, true);
        }}
      />
    );
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-papel-borda bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-6 py-4">
          <button
            onClick={() => navegar({ nome: 'cartoes' })}
            className="-rotate-3 rounded border-2 border-carimbo px-2 py-0.5 font-display text-[10px] font-extrabold uppercase tracking-[0.2em] text-carimbo"
          >
            Fidelidade
          </button>
          <nav className="flex gap-1">
            <Aba
              ativa={tela.nome === 'cartoes' || tela.nome === 'editor' || tela.nome === 'qr'}
              aoClicar={() => navegar({ nome: 'cartoes' })}
            >
              Cartões
            </Aba>
            <Aba ativa={tela.nome === 'balcao'} aoClicar={() => navegar({ nome: 'balcao' })}>
              Balcão
            </Aba>
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <span className="text-sm text-grafite/60">{loja?.trade_name}</span>
            <button
              onClick={() => {
                sessao.limpar();
                setAutenticado(false);
                navegar({ nome: 'entrar' }, true);
              }}
              className="text-sm text-tinta underline underline-offset-4"
            >
              Sair
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-8">
        {tela.nome === 'cartoes' && (
          <Cartoes
            aoAbrirEditor={(v) => {
              setVersao(v);
              navegar(
                v.status === 'draft'
                  ? { nome: 'editor', versaoId: v.id }
                  : { nome: 'qr', versaoId: v.id },
              );
            }}
          />
        )}

        {tela.nome === 'balcao' && <Balcao />}

        {(tela.nome === 'editor' || tela.nome === 'qr') && (
          <div className="space-y-6">
            <button
              onClick={() => navegar({ nome: 'cartoes' })}
              className="text-sm text-tinta underline underline-offset-4"
            >
              ← Voltar para os cartões
            </button>

            {!versao || versao.id !== tela.versaoId ? (
              <p className="text-grafite/50">Carregando…</p>
            ) : tela.nome === 'qr' ? (
              <QrAdesao versao={versao} />
            ) : (
              <Editor
                versao={versao}
                aoSalvar={setVersao}
                aoPublicar={(v) => {
                  setVersao(v);
                  navegar({ nome: 'qr', versaoId: v.id });
                }}
              />
            )}
          </div>
        )}
      </main>
    </div>
  );
}

function Aba({
  ativa,
  aoClicar,
  children,
}: {
  ativa: boolean;
  aoClicar: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={aoClicar}
      aria-current={ativa ? 'page' : undefined}
      className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
        ativa ? 'bg-tinta text-papel' : 'text-grafite/70 hover:bg-papel-sombra'
      }`}
    >
      {children}
    </button>
  );
}
import { useEffect, useState } from 'react';
import { sessao } from './lib/api';
import Entrar from './routes/Entrar';
import Carteira from './routes/Carteira';
import Cartao from './routes/Cartao';
import Aderir from './routes/Aderir';
import Carimbar from './routes/Carimbar';

type Tela =
  | { nome: 'carteira' }
  | { nome: 'cartao'; id: string }
  | { nome: 'aderir'; codigo?: string | null };

/**
 * Rotas na mao em vez de react-router: sao quatro telas e o unico deep link
 * que importa e /aderir/CODIGO, que vem do QR impresso no balcao.
 */
export default function App() {
  const [autenticado, setAutenticado] = useState(() => Boolean(sessao.token()));
  const [codigoPendente, setCodigoPendente] = useState<string | null>(null);
  const [tela, setTela] = useState<Tela>({ nome: 'carteira' });

  // Deep link do QR gerado no balcao: /carimbar/<token>
  const [tokenDaLoja, setTokenDaLoja] = useState<string | null>(() => {
    const m = window.location.pathname.match(/^\/carimbar\/(.+)$/);
    return m ? decodeURIComponent(m[1]) : null;
  });

  useEffect(() => {
    const match = window.location.pathname.match(/^\/aderir\/([A-Za-z0-9]+)/);
    if (match) setTela({ nome: 'aderir', codigo: match[1].toUpperCase() });
  }, []);

  const sairDoCarimbo = () => {
    setTokenDaLoja(null);
    window.history.replaceState(null, '', '/');
  };

  if (tokenDaLoja && autenticado) {
    return <Carimbar token={tokenDaLoja} aoSair={sairDoCarimbo} />;
  }

  if (!autenticado && tela.nome !== 'aderir') {
    return (
      <Entrar
        codigoPendente={codigoPendente}
        aoEntrar={() => {
          setAutenticado(true);
          if (codigoPendente) {
            setTela({ nome: 'aderir', codigo: codigoPendente });
            setCodigoPendente(null);
          }
        }}
      />
    );
  }

  return (
    <div className="min-h-screen">
      {tela.nome === 'carteira' && (
        <Carteira
          aoAbrir={(id) => setTela({ nome: 'cartao', id })}
          aoAderir={() => setTela({ nome: 'aderir' })}
        />
      )}
      {tela.nome === 'cartao' && (
        <Cartao cartaoId={tela.id} aoVoltar={() => setTela({ nome: 'carteira' })} />
      )}
      {tela.nome === 'aderir' && (
        <Aderir
          codigoInicial={tela.codigo}
          autenticado={autenticado}
          aoPrecisarLogin={(codigo) => {
            setCodigoPendente(codigo);
            setTela({ nome: 'carteira' });
          }}
          aoConcluir={(id) => setTela({ nome: 'cartao', id })}
        />
      )}
    </div>
  );
}

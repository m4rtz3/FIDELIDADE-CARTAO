import { useEffect, useState } from 'react';
import { api, sessao, ErroApi } from '../lib/api';
import Logo from '../components/Logo';

/**
 * Login do cliente, em duas etapas.
 *
 * A segunda etapa existe porque o login não tem senha: sem verificar que a
 * pessoa recebe aquele número, saber o telefone de alguém daria acesso à
 * carteira dessa pessoa. O código chega por SMS; em desenvolvimento ele volta
 * na resposta para dar para testar sem provedor.
 */
export function Entrar({
  aoEntrar,
  codigoPendente,
}: {
  aoEntrar: () => void;
  codigoPendente?: string | null;
}) {
  const [etapa, setEtapa] = useState<'telefone' | 'codigo'>('telefone');
  const [telefone, setTelefone] = useState('');
  const [nome, setNome] = useState('');
  const [codigo, setCodigo] = useState('');
  const [dica, setDica] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [reenviarEm, setReenviarEm] = useState(0);

  useEffect(() => {
    if (reenviarEm <= 0) return;
    const t = setTimeout(() => setReenviarEm((s) => s - 1), 1000);
    return () => clearTimeout(t);
  }, [reenviarEm]);

  const numeroCompleto = () => `+55${telefone.replace(/\D/g, '')}`;

  const pedirCodigo = async () => {
    const digitos = telefone.replace(/\D/g, '');
    if (digitos.length < 10) {
      setErro('Informe o telefone com DDD.');
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const r = await api.solicitarCodigo(numeroCompleto());
      setEtapa('codigo');
      setReenviarEm(60);
      // Ambiente de desenvolvimento: mostra o código para dar para testar.
      setDica(r.codigo_de_teste ? `Código para teste: ${r.codigo_de_teste}` : null);
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para enviar o código.');
    } finally {
      setOcupado(false);
    }
  };

  const confirmar = async () => {
    if (codigo.replace(/\D/g, '').length < 4) {
      setErro('Digite o código que você recebeu.');
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const r = await api.entrar(numeroCompleto(), codigo.replace(/\D/g, ''), nome || undefined);
      sessao.salvar(r.access_token);
      aoEntrar();
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para entrar.');
    } finally {
      setOcupado(false);
    }
  };

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <div className="mb-8">
        <div className="mb-3 inline-block">
          <Logo tamanho="grande" />
        </div>
        <h1 className="font-display text-3xl font-extrabold tracking-tight text-tinta-forte">
          {etapa === 'codigo'
            ? 'Confirme o código'
            : codigoPendente
              ? 'Quase lá'
              : 'Seus cartões, num lugar só'}
        </h1>
        <p className="mt-1 text-grafite/60">
          {etapa === 'codigo'
            ? `Enviamos um código para ${numeroCompleto()}.`
            : codigoPendente
              ? 'Informe seu telefone para guardar este cartão.'
              : 'Entre com seu telefone. Sem senha, sem cadastro longo.'}
        </p>
      </div>

      <div className="cartela space-y-3 p-6">
        {etapa === 'telefone' ? (
          <>
            <div>
              <label className="rotulo" htmlFor="telefone">Telefone com DDD</label>
              <input
                id="telefone"
                className="campo font-mono"
                inputMode="tel"
                autoComplete="tel-national"
                placeholder="11 99999-9999"
                value={telefone}
                onChange={(e) => setTelefone(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void pedirCodigo()}
              />
            </div>
            <div>
              <label className="rotulo" htmlFor="nome">Como podemos te chamar (opcional)</label>
              <input id="nome" className="campo" value={nome} onChange={(e) => setNome(e.target.value)} />
            </div>
            {erro && <p className="text-sm text-carimbo">{erro}</p>}
            <button onClick={() => void pedirCodigo()} className="btn-primario w-full" disabled={ocupado}>
              {ocupado ? 'Enviando…' : 'Enviar código'}
            </button>
          </>
        ) : (
          <>
            <div>
              <label className="rotulo" htmlFor="codigo">Código de 6 dígitos</label>
              <input
                id="codigo"
                className="campo text-center font-mono text-2xl tracking-[0.4em]"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={7}
                autoFocus
                placeholder="000000"
                value={codigo}
                onChange={(e) => setCodigo(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void confirmar()}
              />
            </div>

            {dica && (
              <p className="rounded-lg bg-papel-sombra/60 px-3 py-2 font-mono text-xs text-grafite/70">
                {dica}
              </p>
            )}
            {erro && <p className="text-sm text-carimbo">{erro}</p>}

            <button onClick={() => void confirmar()} className="btn-primario w-full" disabled={ocupado}>
              {ocupado ? 'Entrando…' : 'Entrar'}
            </button>

            <div className="flex items-center justify-between text-sm">
              <button
                onClick={() => {
                  setEtapa('telefone');
                  setCodigo('');
                  setErro(null);
                }}
                className="text-tinta underline underline-offset-4"
              >
                Trocar o número
              </button>
              <button
                onClick={() => void pedirCodigo()}
                disabled={reenviarEm > 0 || ocupado}
                className="text-tinta underline underline-offset-4 disabled:no-underline disabled:opacity-40"
              >
                {reenviarEm > 0 ? `Reenviar em ${reenviarEm}s` : 'Reenviar código'}
              </button>
            </div>
          </>
        )}
      </div>
    </main>
  );
}

export default Entrar;
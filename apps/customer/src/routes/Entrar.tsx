import { useState } from 'react';
import { api, sessao, ErroApi } from '../lib/api';

export function Entrar({ aoEntrar, codigoPendente }: { aoEntrar: () => void; codigoPendente?: string | null }) {
  const [telefone, setTelefone] = useState('');
  const [nome, setNome] = useState('');
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const entrar = async () => {
    const digitos = telefone.replace(/\D/g, '');
    if (digitos.length < 10) {
      setErro('Informe o telefone com DDD.');
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const r = await api.entrar(`+55${digitos}`, nome || undefined);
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
        <div className="mb-3 inline-block -rotate-3 rounded border-2 border-carimbo px-3 py-1 font-display text-xs font-extrabold uppercase tracking-[0.2em] text-carimbo">
          Meus cartões
        </div>
        <h1 className="font-display text-3xl font-extrabold tracking-tight text-tinta-forte">
          {codigoPendente ? 'Quase lá' : 'Seus cartões, num lugar só'}
        </h1>
        <p className="mt-1 text-grafite/60">
          {codigoPendente
            ? 'Informe seu telefone para guardar este cartão.'
            : 'Entre com seu telefone. Sem senha, sem cadastro longo.'}
        </p>
      </div>

      <div className="cartela space-y-3 p-6">
        <div>
          <label className="rotulo" htmlFor="telefone">Telefone com DDD</label>
          <input
            id="telefone"
            className="campo font-mono"
            inputMode="tel"
            placeholder="11 99999-9999"
            value={telefone}
            onChange={(e) => setTelefone(e.target.value)}
          />
        </div>
        <div>
          <label className="rotulo" htmlFor="nome">Como podemos te chamar (opcional)</label>
          <input id="nome" className="campo" value={nome} onChange={(e) => setNome(e.target.value)} />
        </div>
        {erro && <p className="text-sm text-carimbo">{erro}</p>}
        <button onClick={() => void entrar()} className="btn-primario w-full" disabled={ocupado}>
          {ocupado ? 'Entrando…' : 'Entrar'}
        </button>
      </div>
    </main>
  );
}

export default Entrar;

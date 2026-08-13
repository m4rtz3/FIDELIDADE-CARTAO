import { useEffect, useState } from 'react';
import { CardRenderer } from '@fidelidade/card-renderer';
import { api, ErroApi, urlDoAsset } from '../lib/api';

type Previa = Awaited<ReturnType<typeof api.previa>>;

/**
 * Preview antes do login: quem escaneia o QR ve o que ganha ANTES de digitar
 * telefone. Exigir cadastro para so entao mostrar o cartao mata a conversao.
 */
export function Aderir({
  codigoInicial,
  autenticado,
  aoPrecisarLogin,
  aoConcluir,
}: {
  codigoInicial?: string | null;
  autenticado: boolean;
  aoPrecisarLogin: (codigo: string) => void;
  aoConcluir: (cartaoId: string) => void;
}) {
  const [codigo, setCodigo] = useState(codigoInicial ?? '');
  const [previa, setPrevia] = useState<Previa | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const buscar = async (valor: string) => {
    setErro(null);
    setOcupado(true);
    try {
      setPrevia(await api.previa(valor.trim().toUpperCase()));
    } catch (e) {
      setPrevia(null);
      setErro(e instanceof ErroApi ? e.message : 'Código não encontrado.');
    } finally {
      setOcupado(false);
    }
  };

  useEffect(() => {
    if (codigoInicial) void buscar(codigoInicial);
  }, [codigoInicial]);

  const aderir = async () => {
    if (!previa) return;
    if (!autenticado) {
      aoPrecisarLogin(previa.enrollment_code);
      return;
    }
    setOcupado(true);
    try {
      const cartao = await api.aderir(previa.enrollment_code);
      aoConcluir(cartao.id);
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para adicionar o cartão.');
    } finally {
      setOcupado(false);
    }
  };

  return (
    <div className="mx-auto max-w-md space-y-5 px-4 py-6">
      <h1 className="font-display text-2xl font-extrabold tracking-tight text-tinta-forte">
        Adicionar cartão
      </h1>

      <div className="cartela space-y-3 p-4">
        <label className="rotulo" htmlFor="codigo">Código do balcão</label>
        <div className="flex gap-2">
          <input
            id="codigo"
            className="campo font-mono uppercase tracking-[0.2em]"
            placeholder="ABC12XYZ"
            value={codigo}
            onChange={(e) => setCodigo(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && void buscar(codigo)}
          />
          <button onClick={() => void buscar(codigo)} className="btn-secundario" disabled={ocupado}>
            Buscar
          </button>
        </div>
        {erro && <p className="text-sm text-carimbo">{erro}</p>}
      </div>

      {previa && (
        <div className="space-y-4">
          <div className="cartela overflow-hidden p-4">
            <CardRenderer
              design={previa.design}
              stamps={0}
              stampGoal={previa.stamp_goal}
              resolveAsset={urlDoAsset}
            />
          </div>
          <div className="text-center">
            <p className="font-display text-xs font-extrabold uppercase tracking-[0.2em] text-carimbo">
              {previa.tenant_name}
            </p>
            <h2 className="font-display text-xl font-extrabold text-tinta-forte">{previa.reward_label}</h2>
            <p className="text-grafite/60">a cada {previa.stamp_goal} selos</p>
          </div>
          {previa.terms && (
            <p className="rounded-lg bg-papel-sombra/60 p-3 text-xs text-grafite/70">{previa.terms}</p>
          )}
          <button onClick={() => void aderir()} className="btn-primario w-full" disabled={ocupado}>
            {autenticado ? 'Quero este cartão' : 'Continuar'}
          </button>
        </div>
      )}
    </div>
  );
}

export default Aderir;

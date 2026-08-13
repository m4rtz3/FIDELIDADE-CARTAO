import { useEffect, useState } from 'react';
import { modelos, ErroApi, type Versao } from '../lib/api';

/** O QR que vive impresso no balcao. Estatico e publico de proposito. */
export function QrAdesao({ versao }: { versao: Versao }) {
  const [dados, setDados] = useState<{ enrollment_code: string; enrollment_url: string; qr_svg: string } | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    modelos
      .qrAdesao(versao.id)
      .then(setDados)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não deu para carregar o QR.'));
  }, [versao.id]);

  if (erro) return <p className="text-carimbo">{erro}</p>;
  if (!dados) return <p className="text-grafite/50">Carregando…</p>;

  return (
    <section className="cartela mx-auto max-w-sm p-6 text-center print:border-0 print:shadow-none">
      <p className="font-display text-xs font-extrabold uppercase tracking-[0.2em] text-carimbo">
        Cartão fidelidade
      </p>
      <h3 className="mt-1 font-display text-xl font-extrabold text-tinta-forte">{versao.reward_label}</h3>
      <p className="text-sm text-grafite/60">a cada {versao.stamp_goal} selos</p>

      <div className="my-5 [&_svg]:mx-auto [&_svg]:h-auto [&_svg]:w-full [&_svg]:max-w-[260px]" dangerouslySetInnerHTML={{ __html: dados.qr_svg }} />

      <p className="font-mono text-lg font-bold tracking-[0.25em] text-tinta">{dados.enrollment_code}</p>
      <p className="mt-2 text-sm text-grafite/60">
        Aponte a câmera para começar seu cartão.
      </p>

      <div className="mt-4 rounded-lg bg-papel-sombra/50 p-3 text-left print:hidden">
        <p className="rotulo">Para onde o QR leva</p>
        <p className="break-all font-mono text-xs text-grafite/70">{dados.enrollment_url}</p>
        {dados.enrollment_url.includes('localhost') ? (
          <p className="mt-2 text-xs text-carimbo">
            Este endereço só abre neste computador. Para testar com o celular,
            os dois precisam estar no mesmo Wi-Fi e o app do cliente precisa
            estar rodando.
          </p>
        ) : (
          <p className="mt-2 text-xs text-grafite/50">
            Escaneie com o celular no mesmo Wi-Fi deste computador.
          </p>
        )}
      </div>

      <button onClick={() => window.print()} className="btn-secundario mt-5 w-full print:hidden">
        Imprimir para o balcão
      </button>
    </section>
  );
}

export default QrAdesao;

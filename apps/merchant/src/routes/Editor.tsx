/**
 * Editor do cartão.
 *
 * Arrasto direto no SVG em vez de Konva: o renderer já desenha em SVG, então
 * usar a mesma superfície garante que o que a loja vê no editor é
 * exatamente o que o cliente vê no celular. Um canvas separado abriria a
 * porta para os dois divergirem.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CardRenderer,
  FONTES,
  GRUPOS_DE_FONTE,
  addLayer,
  findStampGrid,
  layerBounds,
  moveLayer,
  newLayerId,
  removeLayer,
  updateLayer,
  type CardDesign,
  type Layer,
  type LayerType,
  type StampShape,
} from '@fidelidade/card-renderer';
import { modelos, imagens, urlDoAsset, type Asset, type Versao, ErroApi } from '../lib/api';

interface Props {
  versao: Versao;
  aoSalvar: (v: Versao) => void;
  aoPublicar: (v: Versao) => void;
}

const ATRASO_AUTOSAVE = 900;

/**
 * Lê um <input type="number"> sem deixar campo vazio virar 0.
 *
 * `Number('')` é 0, e 0 aqui é veneno: `columns = 0` faz `i % 0` dar NaN e
 * `i / 0` dar Infinity, o que quebra o SVG inteiro; `stamp_goal = 0` é
 * rejeitado pelo backend com 422. Enquanto a pessoa apaga para digitar outro
 * número, mantemos o valor anterior.
 */
function lerNumero(texto: string, anterior: number, minimo: number, maximo: number): number {
  if (texto.trim() === '') return anterior;
  const n = Number(texto);
  if (!Number.isFinite(n)) return anterior;
  return Math.min(maximo, Math.max(minimo, n));
}

export function Editor({ versao, aoSalvar, aoPublicar }: Props) {
  const [design, setDesign] = useState<CardDesign>(versao.design);
  const [meta, setMeta] = useState(versao.stamp_goal);
  const [premio, setPremio] = useState(versao.reward_label);
  const [modo, setModo] = useState(versao.stamp_mode);
  const [intervalo, setIntervalo] = useState(versao.stamp_cooldown_seconds);
  const [validade, setValidade] = useState(versao.card_validity_days);
  const [selecionada, setSelecionada] = useState<string | null>(null);
  const [estado, setEstado] = useState<'salvo' | 'salvando' | 'pendente' | 'erro'>('salvo');
  const [erro, setErro] = useState<string | null>(null);

  const publicada = versao.status !== 'draft';

  // Biblioteca de imagens da loja, carregada uma vez e reusada pelo renderer.
  const [biblioteca, setBiblioteca] = useState<Asset[]>([]);
  useEffect(() => {
    imagens.listar().then(setBiblioteca).catch(() => setBiblioteca([]));
  }, []);

  // O renderer não conhece a API: recebe a função de resolver o asset.
  const resolverAsset = useCallback((assetId: string) => urlDoAsset(assetId), []);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const arrasto = useRef<{ id: string; dx: number; dy: number } | null>(null);
  const primeiraRenderizacao = useRef(true);

  const camadaSelecionada = useMemo(
    () => design.layers.find((l) => l.id === selecionada) ?? null,
    [design, selecionada],
  );

  // ---- Autosave com debounce -------------------------------------------
  useEffect(() => {
    if (publicada) return;
    if (primeiraRenderizacao.current) {
      primeiraRenderizacao.current = false;
      return;
    }
    // Guarda extra: mesmo com os inputs protegidos, nao vale a pena mandar um
    // rascunho invalido e receber 422 — o backend rejeita e a pessoa so veria
    // "Falha ao salvar" sem entender o motivo.
    if (!Number.isFinite(meta) || meta < 1 || meta > 100) {
      setEstado('erro');
      setErro('A quantidade de selos precisa ficar entre 1 e 100.');
      return;
    }

    setEstado('pendente');
    const timer = setTimeout(async () => {
      setEstado('salvando');
      try {
        const salva = await modelos.salvarRascunho(versao.id, {
          design,
          stamp_goal: meta,
          reward_label: premio,
          stamp_mode: modo,
          stamp_cooldown_seconds: intervalo,
          card_validity_days: validade,
        } as Partial<Versao>);
        setEstado('salvo');
        setErro(null);
        aoSalvar(salva);
      } catch (e) {
        setEstado('erro');
        setErro(e instanceof ErroApi ? e.message : 'Falha ao salvar');
      }
    }, ATRASO_AUTOSAVE);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [design, meta, premio, modo, intervalo, validade]);

  // ---- Arrasto ----------------------------------------------------------
  const paraCoordenadaSvg = useCallback((e: React.PointerEvent | PointerEvent) => {
    const svg = svgRef.current;
    if (!svg) return { x: 0, y: 0 };
    const caixa = svg.getBoundingClientRect();
    const escala = design.canvas.width / caixa.width;
    return {
      x: (e.clientX - caixa.left) * escala,
      y: (e.clientY - caixa.top) * escala,
    };
  }, [design.canvas.width]);

  const iniciarArrasto = (e: React.PointerEvent, id: string) => {
    if (publicada) return;
    const camada = design.layers.find((l) => l.id === id);
    if (!camada || camada.locked) return;
    const ponto = paraCoordenadaSvg(e);
    arrasto.current = { id, dx: ponto.x - camada.x, dy: ponto.y - camada.y };
    setSelecionada(id);
    (e.target as Element).setPointerCapture?.(e.pointerId);
  };

  const moverArrasto = (e: React.PointerEvent) => {
    if (!arrasto.current) return;
    const ponto = paraCoordenadaSvg(e);
    const { id, dx, dy } = arrasto.current;
    setDesign((d) =>
      updateLayer(d, id, {
        x: Math.round(ponto.x - dx),
        y: Math.round(ponto.y - dy),
      } as Partial<Layer>),
    );
  };

  const terminarArrasto = () => {
    arrasto.current = null;
  };

  // ---- Teclado ----------------------------------------------------------
  useEffect(() => {
    const aoTeclar = (e: KeyboardEvent) => {
      if (!selecionada || publicada) return;
      const alvo = e.target as HTMLElement;
      if (alvo.tagName === 'INPUT' || alvo.tagName === 'TEXTAREA') return;

      const passo = e.shiftKey ? 10 : 1;
      const mapa: Record<string, [number, number]> = {
        ArrowUp: [0, -passo],
        ArrowDown: [0, passo],
        ArrowLeft: [-passo, 0],
        ArrowRight: [passo, 0],
      };
      if (mapa[e.key]) {
        e.preventDefault();
        const camada = design.layers.find((l) => l.id === selecionada);
        if (!camada) return;
        setDesign((d) =>
          updateLayer(d, selecionada, {
            x: camada.x + mapa[e.key][0],
            y: camada.y + mapa[e.key][1],
          } as Partial<Layer>),
        );
      }
      if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault();
        setDesign((d) => removeLayer(d, selecionada));
        setSelecionada(null);
      }
    };
    window.addEventListener('keydown', aoTeclar);
    return () => window.removeEventListener('keydown', aoTeclar);
  }, [selecionada, design.layers, publicada]);

  // ---- Adicionar camadas ------------------------------------------------
  const adicionarImagem = (asset: Asset) => {
    // Encaixa a imagem em no máximo 200px de largura, preservando proporção —
    // logo de 3000px entraria estourando o cartão inteiro.
    const proporcao = asset.width && asset.height ? asset.height / asset.width : 1;
    const largura = Math.min(200, asset.width ?? 160);
    const nova: Layer = {
      type: 'image',
      id: newLayerId('imagem'),
      x: 40,
      y: 200,
      assetId: asset.id,
      width: largura,
      height: Math.round(largura * proporcao),
      cornerRadius: 0,
    };
    setDesign((d) => addLayer(d, nova));
    setSelecionada(nova.id);
  };

  const adicionar = (tipo: LayerType) => {
    const base = { x: 40, y: 200 };
    const nova: Record<LayerType, Layer> = {
      rect: { type: 'rect', id: newLayerId('forma'), ...base, width: 120, height: 60, fill: '#2C2A6B', cornerRadius: 8 },
      ellipse: { type: 'ellipse', id: newLayerId('circulo'), ...base, radiusX: 40, radiusY: 40, fill: '#E0533D' },
      text: { type: 'text', id: newLayerId('texto'), ...base, text: 'Novo texto', fontSize: 18, fill: '#2A2724' },
      image: { type: 'image', id: newLayerId('imagem'), ...base, assetId: '', width: 120, height: 120 },
      stampGrid: { type: 'stampGrid', id: newLayerId('selos'), ...base, columns: 5, cellSize: 48, gap: 8, shape: 'circle' },
    };
    if (tipo === 'stampGrid' && findStampGrid(design)) {
      setErro('O cartão só pode ter uma grade de selos.');
      return;
    }
    setDesign((d) => addLayer(d, nova[tipo]));
    setSelecionada(nova[tipo].id);
  };

  const publicar = async () => {
    try {
      const publicadaAgora = await modelos.publicar(versao.id);
      aoPublicar(publicadaAgora);
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Falha ao publicar');
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      {/* ---------------- Canvas ---------------- */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          {(['text', 'rect', 'ellipse', 'stampGrid'] as LayerType[]).map((t) => (
            <button
              key={t}
              onClick={() => adicionar(t)}
              disabled={publicada}
              className="btn-secundario text-sm"
            >
              {{ text: 'Texto', rect: 'Retângulo', ellipse: 'Círculo', stampGrid: 'Grade de selos', image: 'Imagem' }[t]}
            </button>
          ))}
          <span className="ml-auto font-mono text-xs text-grafite/50">
            {publicada
              ? 'Publicado — somente leitura'
              : { salvo: 'Salvo', salvando: 'Salvando…', pendente: 'Alterações não salvas', erro: 'Falha ao salvar' }[estado]}
          </span>
        </div>

        <div
          className="cartela overflow-hidden p-6"
          onPointerMove={moverArrasto}
          onPointerUp={terminarArrasto}
          onPointerLeave={terminarArrasto}
        >
          <svg
            ref={svgRef}
            viewBox={`0 0 ${design.canvas.width} ${design.canvas.height}`}
            className="w-full touch-none select-none"
            style={{ height: 'auto' }}
          >
            <CardPassthrough
              design={design}
              meta={meta}
              selecionada={selecionada}
              aoPressionar={iniciarArrasto}
              resolverAsset={resolverAsset}
            />
          </svg>
        </div>

        <p className="text-sm text-grafite/60">
          Arraste para posicionar. Setas movem 1px, com Shift movem 10px, Delete
          remove a camada selecionada.
        </p>
      </div>

      {/* ---------------- Inspetor ---------------- */}
      <aside className="space-y-5">
        {erro && (
          <div className="rounded-lg border border-carimbo/30 bg-carimbo/5 px-3 py-2 text-sm text-carimbo">
            {erro}
          </div>
        )}

        <section className="cartela p-4">
          <h3 className="font-display text-sm font-bold uppercase tracking-wider text-grafite/70">
            Aparência do cartão
          </h3>
          <div className="mt-3 space-y-3">
            <CorSeletor
              rotulo="Cor de fundo"
              valor={design.canvas.background}
              aoMudar={(background) =>
                setDesign((d) => ({ ...d, canvas: { ...d.canvas, background } }))
              }
            />
            <div>
              <label className="rotulo">Cantos arredondados</label>
              <input
                type="range"
                min={0}
                max={48}
                className="w-full accent-tinta"
                value={design.canvas.cornerRadius ?? 16}
                disabled={publicada}
                onChange={(e) =>
                  setDesign((d) => ({
                    ...d,
                    canvas: { ...d.canvas, cornerRadius: lerNumero(e.target.value, d.canvas.cornerRadius ?? 16, 0, 48) },
                  }))
                }
              />
            </div>
            <div>
              <label className="rotulo">Paletas prontas</label>
              <div className="flex flex-wrap gap-2">
                {PALETAS.map((paleta) => (
                  <button
                    key={paleta.nome}
                    type="button"
                    disabled={publicada}
                    title={paleta.nome}
                    onClick={() =>
                      setDesign((d) => ({
                        ...d,
                        canvas: { ...d.canvas, background: paleta.fundo },
                      }))
                    }
                    className="h-8 w-8 rounded-full border border-papel-borda transition hover:scale-110"
                    style={{ background: paleta.fundo }}
                  >
                    <span className="sr-only">{paleta.nome}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </section>

        <BibliotecaDeImagens
          biblioteca={biblioteca}
          setBiblioteca={setBiblioteca}
          desabilitado={publicada}
          aoInserir={adicionarImagem}
          aoErro={setErro}
        />

        <section className="cartela p-4">
          <h3 className="font-display text-sm font-bold uppercase tracking-wider text-grafite/70">
            Regras do cartão
          </h3>
          <div className="mt-3 space-y-3">
            <div>
              <label className="rotulo" htmlFor="premio">Prêmio</label>
              <input
                id="premio"
                className="campo"
                value={premio}
                disabled={publicada}
                onChange={(e) => setPremio(e.target.value)}
                placeholder="Um café grátis"
              />
            </div>
            <div>
              <label className="rotulo" htmlFor="meta">Quantos selos</label>
              <input
                id="meta"
                type="number"
                min={1}
                max={100}
                className="campo font-mono"
                value={meta}
                disabled={publicada}
                onChange={(e) => setMeta(lerNumero(e.target.value, meta, 1, 100))}
              />
            </div>
            <div>
              <label className="rotulo" htmlFor="modo">Como carimbar</label>
              <select
                id="modo"
                className="campo"
                value={modo}
                disabled={publicada}
                onChange={(e) => setModo(e.target.value as Versao['stamp_mode'])}
              >
                <option value="both">Os dois jeitos</option>
                <option value="store_qr">Loja mostra o QR</option>
                <option value="customer_qr">Cliente mostra o QR</option>
              </select>
              <p className="mt-1 text-xs text-grafite/50">
                O QR do cliente muda a cada 30s — print de tela não vira carimbo
                depois.
              </p>
            </div>
            <div>
              <label className="rotulo" htmlFor="intervalo">Intervalo mínimo entre selos (segundos)</label>
              <input
                id="intervalo"
                type="number"
                min={0}
                className="campo font-mono"
                value={intervalo}
                disabled={publicada}
                onChange={(e) => setIntervalo(lerNumero(e.target.value, intervalo, 0, 86400))}
              />
            </div>
            <div>
              <label className="rotulo" htmlFor="validade">Validade do cartão (dias, vazio = sem prazo)</label>
              <input
                id="validade"
                type="number"
                min={1}
                className="campo font-mono"
                value={validade ?? ''}
                disabled={publicada}
                onChange={(e) =>
                  setValidade(e.target.value.trim() === '' ? null : lerNumero(e.target.value, validade ?? 30, 1, 3650))
                }
              />
            </div>
          </div>
        </section>

        {camadaSelecionada && !publicada && (
          <InspetorCamada
            camada={camadaSelecionada}
            aoMudar={(patch) => setDesign((d) => updateLayer(d, camadaSelecionada.id, patch))}
            aoRemover={() => {
              setDesign((d) => removeLayer(d, camadaSelecionada.id));
              setSelecionada(null);
            }}
            aoReordenar={(delta) => setDesign((d) => moveLayer(d, camadaSelecionada.id, delta))}
          />
        )}

        {!publicada && (
          <button onClick={publicar} className="btn-primario w-full">
            Publicar cartão
          </button>
        )}
        {!publicada && (
          <p className="text-xs text-grafite/50">
            Publicar congela esta versão e gera o QR de adesão. Para mudar as
            regras depois, você cria a próxima versão — quem já tem cartão
            continua na regra que aceitou.
          </p>
        )}
      </aside>
    </div>
  );
}

/** Reusa o renderer, mas com handlers de arrasto por camada. */
function CardPassthrough({
  design,
  meta,
  selecionada,
  aoPressionar,
  resolverAsset,
}: {
  design: CardDesign;
  meta: number;
  selecionada: string | null;
  aoPressionar: (e: React.PointerEvent, id: string) => void;
  resolverAsset: (id: string) => string;
}) {
  return (
    <>
      <foreignObject width="0" height="0" />
      <g>
        <CardRenderer
          design={design}
          stamps={Math.ceil(meta / 3)}
          stampGoal={meta}
          resolveAsset={resolverAsset}
        />
      </g>
      {/* Camada de captura: retângulos invisíveis sobre cada elemento. */}
      {design.layers.map((camada) => {
        const caixa = layerBounds(camada, meta);
        const ativa = camada.id === selecionada;
        return (
          <rect
            key={camada.id}
            x={camada.x + caixa.x}
            y={camada.y + caixa.y}
            width={caixa.width}
            height={caixa.height}
            fill="transparent"
            stroke={ativa ? '#2C2A6B' : 'transparent'}
            strokeWidth={2}
            strokeDasharray="6 4"
            style={{ cursor: camada.locked ? 'not-allowed' : 'move' }}
            onPointerDown={(e) => aoPressionar(e, camada.id)}
          />
        );
      })}
    </>
  );
}

function InspetorCamada({
  camada,
  aoMudar,
  aoRemover,
  aoReordenar,
}: {
  camada: Layer;
  aoMudar: (patch: Partial<Layer>) => void;
  aoRemover: () => void;
  aoReordenar: (delta: number) => void;
}) {
  return (
    <section className="cartela p-4">
      <div className="flex items-center justify-between">
        <h3 className="font-display text-sm font-bold uppercase tracking-wider text-grafite/70">
          {{ text: 'Texto', rect: 'Retângulo', ellipse: 'Círculo', image: 'Imagem', stampGrid: 'Grade de selos' }[camada.type]}
        </h3>
        <div className="flex gap-1">
          <button onClick={() => aoReordenar(-1)} className="rounded px-2 py-1 text-xs hover:bg-papel-sombra" title="Enviar para trás">↓</button>
          <button onClick={() => aoReordenar(1)} className="rounded px-2 py-1 text-xs hover:bg-papel-sombra" title="Trazer para frente">↑</button>
        </div>
      </div>

      <div className="mt-3 space-y-3">
        {camada.type === 'text' && (
          <>
            <div>
              <label className="rotulo">Conteúdo</label>
              <input className="campo" value={camada.text} onChange={(e) => aoMudar({ text: e.target.value } as Partial<Layer>)} />
            </div>
            <div>
              <label className="rotulo">Fonte</label>
              <select
                className="campo"
                value={camada.fontFamily ?? 'Inter'}
                onChange={(e) => aoMudar({ fontFamily: e.target.value } as Partial<Layer>)}
                style={{ fontFamily: `'${camada.fontFamily ?? 'Inter'}', sans-serif` }}
              >
                {GRUPOS_DE_FONTE.map((grupo) => (
                  <optgroup key={grupo} label={grupo}>
                    {FONTES.filter((f) => f.grupo === grupo).map((fonte) => (
                      <option
                        key={fonte.valor}
                        value={fonte.valor}
                        style={{ fontFamily: `'${fonte.valor}', sans-serif` }}
                      >
                        {fonte.rotulo}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
              <p
                className="mt-1.5 truncate text-lg text-grafite/70"
                style={{ fontFamily: `'${camada.fontFamily ?? 'Inter'}', sans-serif` }}
                aria-hidden="true"
              >
                {camada.text || 'Exemplo do texto'}
              </p>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="rotulo">Tamanho</label>
                <input type="number" className="campo font-mono" value={camada.fontSize ?? 16} onChange={(e) => aoMudar({ fontSize: lerNumero(e.target.value, camada.fontSize ?? 16, 6, 200) } as Partial<Layer>)} />
              </div>
              <div>
                <label className="rotulo">Peso</label>
                <select className="campo" value={camada.fontWeight ?? 400} onChange={(e) => aoMudar({ fontWeight: Number(e.target.value) } as Partial<Layer>)}>
                  <option value={400}>Normal</option>
                  <option value={600}>Semibold</option>
                  <option value={800}>Bold</option>
                </select>
              </div>
            </div>
            <div>
              <label className="rotulo" id="rotulo-alinhamento">Alinhamento</label>
              <div className="flex gap-1" role="group" aria-labelledby="rotulo-alinhamento">
                {ALINHAMENTOS.map((opcao) => {
                  const ativo = (camada.align ?? 'left') === opcao.valor;
                  return (
                    <button
                      key={opcao.valor}
                      type="button"
                      aria-pressed={ativo}
                      title={opcao.rotulo}
                      onClick={() => aoMudar({ align: opcao.valor } as Partial<Layer>)}
                      className={`flex-1 rounded-lg border px-2 py-2 transition ${
                        ativo
                          ? 'border-tinta bg-tinta text-papel'
                          : 'border-papel-borda bg-white hover:bg-papel-sombra'
                      }`}
                    >
                      <span aria-hidden="true" className="block leading-none">{opcao.icone}</span>
                      <span className="sr-only">{opcao.rotulo}</span>
                    </button>
                  );
                })}
              </div>
              {camada.align && camada.align !== 'left' && !camada.width && (
                <p className="mt-1 text-xs text-grafite/50">
                  Defina uma largura abaixo para o alinhamento ter efeito.
                </p>
              )}
            </div>
            <div>
              <label className="rotulo">Largura da caixa (vazio = ajusta ao texto)</label>
              <input
                type="number"
                className="campo font-mono"
                value={camada.width ?? ''}
                placeholder="auto"
                onChange={(e) =>
                  aoMudar({
                    width: e.target.value.trim() === '' ? null : lerNumero(e.target.value, camada.width ?? 200, 20, 2000),
                  } as Partial<Layer>)
                }
              />
            </div>
            <CorSeletor rotulo="Cor" valor={camada.fill ?? '#111111'} aoMudar={(fill) => aoMudar({ fill } as Partial<Layer>)} />
          </>
        )}

        {camada.type === 'image' && (
          <>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="rotulo">Largura</label>
                <input
                  type="number"
                  className="campo font-mono"
                  value={Math.round(camada.width)}
                  onChange={(e) => {
                    const largura = lerNumero(e.target.value, camada.width, 1, 2000);
                    // Mantém a proporção: redimensionar só a largura deforma
                    // logo, e quem percebe é o cliente no celular.
                    const proporcao = camada.height / camada.width;
                    aoMudar({ width: largura, height: Math.round(largura * proporcao) } as Partial<Layer>);
                  }}
                />
              </div>
              <div>
                <label className="rotulo">Altura</label>
                <input
                  type="number"
                  className="campo font-mono"
                  value={Math.round(camada.height)}
                  onChange={(e) => aoMudar({ height: lerNumero(e.target.value, camada.height, 1, 2000) } as Partial<Layer>)}
                />
              </div>
            </div>
            <div>
              <label className="rotulo">Cantos arredondados</label>
              <input
                type="range"
                min={0}
                max={Math.round(Math.min(camada.width, camada.height) / 2)}
                className="w-full accent-tinta"
                value={camada.cornerRadius ?? 0}
                onChange={(e) => aoMudar({ cornerRadius: lerNumero(e.target.value, camada.cornerRadius ?? 0, 0, 1000) } as Partial<Layer>)}
              />
            </div>
          </>
        )}

        {(camada.type === 'rect' || camada.type === 'ellipse') && (
          <CorSeletor rotulo="Preenchimento" valor={camada.fill} aoMudar={(fill) => aoMudar({ fill } as Partial<Layer>)} />
        )}

        {camada.type === 'stampGrid' && (
          <>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="rotulo">Colunas</label>
                <input type="number" min={1} max={10} className="campo font-mono" value={camada.columns ?? 5} onChange={(e) => aoMudar({ columns: lerNumero(e.target.value, camada.columns ?? 5, 1, 10) } as Partial<Layer>)} />
              </div>
              <div>
                <label className="rotulo">Tamanho</label>
                <input type="number" className="campo font-mono" value={camada.cellSize ?? 48} onChange={(e) => aoMudar({ cellSize: lerNumero(e.target.value, camada.cellSize ?? 48, 8, 200) } as Partial<Layer>)} />
              </div>
            </div>
            <div>
              <label className="rotulo">Formato do selo</label>
              <select className="campo" value={camada.shape ?? 'circle'} onChange={(e) => aoMudar({ shape: e.target.value as StampShape } as Partial<Layer>)}>
                <option value="circle">Círculo</option>
                <option value="square">Quadrado</option>
                <option value="rounded">Quadrado arredondado</option>
                <option value="star">Estrela</option>
                <option value="heart">Coração</option>
              </select>
            </div>
            <CorSeletor rotulo="Selo carimbado" valor={camada.filledFill ?? '#16a34a'} aoMudar={(filledFill) => aoMudar({ filledFill } as Partial<Layer>)} />
            <div>
              <label className="rotulo">Marca no selo carimbado</label>
              <input className="campo" maxLength={2} placeholder="★" value={camada.filledIcon ?? ''} onChange={(e) => aoMudar({ filledIcon: e.target.value || null } as Partial<Layer>)} />
            </div>
            <RotulosDeQuadrado camada={camada} aoMudar={aoMudar} />
          </>
        )}

        <button onClick={aoRemover} className="btn-secundario w-full text-sm text-carimbo">
          Remover camada
        </button>
      </div>
    </section>
  );
}

function RotulosDeQuadrado({
  camada,
  aoMudar,
}: {
  camada: Extract<Layer, { type: 'stampGrid' }>;
  aoMudar: (patch: Partial<Layer>) => void;
}) {
  const [numero, setNumero] = useState('');
  const [texto, setTexto] = useState('');
  const rotulos = camada.cellLabels ?? {};

  const adicionar = () => {
    if (!numero || !texto) return;
    aoMudar({ cellLabels: { ...rotulos, [numero]: texto } } as Partial<Layer>);
    setNumero('');
    setTexto('');
  };

  return (
    <div className="rounded-lg bg-papel-sombra/50 p-3">
      <label className="rotulo">Mensagem em um quadrado</label>
      <div className="flex gap-2">
        <input className="campo w-16 font-mono" placeholder="3" value={numero} onChange={(e) => setNumero(e.target.value.replace(/\D/g, ''))} />
        <input className="campo flex-1" placeholder="Brinde!" value={texto} onChange={(e) => setTexto(e.target.value)} />
        <button onClick={adicionar} className="btn-secundario px-3">+</button>
      </div>
      {Object.entries(rotulos).length > 0 && (
        <ul className="mt-2 space-y-1">
          {Object.entries(rotulos).map(([n, t]) => (
            <li key={n} className="flex items-center justify-between text-sm">
              <span><span className="font-mono text-grafite/50">{n}.</span> {t}</span>
              <button
                onClick={() => {
                  const copia = { ...rotulos };
                  delete copia[n];
                  aoMudar({ cellLabels: copia } as Partial<Layer>);
                }}
                className="text-xs text-carimbo"
              >
                remover
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/**
 * Normaliza o que a pessoa digita para um hex valido.
 *
 * Digitar "2b89e9" sem o # quebrava duas coisas de uma vez: o <input
 * type="color"> reclamava no console e o backend rejeitava o design inteiro
 * com 422, porque o schema exige o formato #rrggbb. Aceitar 3, 6 ou 8 digitos
 * com ou sem # resolve os dois.
 */
function normalizarCor(texto: string, anterior: string): string {
  const limpo = (texto || '').trim().replace(/^#/, '');
  if (/^[0-9a-fA-F]{3}$/.test(limpo) || /^[0-9a-fA-F]{6}$/.test(limpo) || /^[0-9a-fA-F]{8}$/.test(limpo)) {
    return `#${limpo}`;
  }
  return anterior;
}

function CorSeletor({
  rotulo,
  valor,
  aoMudar,
}: {
  rotulo: string;
  valor: string;
  aoMudar: (cor: string) => void;
}) {
  // Estado local para o campo de texto: enquanto a pessoa digita "2b8", o
  // valor ainda nao e um hex valido e nao pode subir para o design.
  const [texto, setTexto] = useState(valor);
  useEffect(() => setTexto(valor), [valor]);

  return (
    <div>
      <label className="rotulo">{rotulo}</label>
      <div className="flex gap-2">
        <input
          type="color"
          value={/^#[0-9a-fA-F]{6}$/.test(valor) ? valor : '#000000'}
          onChange={(e) => aoMudar(e.target.value)}
          className="h-10 w-12 cursor-pointer rounded border border-papel-borda"
        />
        <input
          className="campo font-mono"
          value={texto}
          placeholder="#2C2A6B"
          onChange={(e) => setTexto(e.target.value)}
          onBlur={() => {
            const cor = normalizarCor(texto, valor);
            setTexto(cor);
            if (cor !== valor) aoMudar(cor);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
          }}
        />
      </div>
    </div>
  );
}

/** Combinações prontas — a maioria das lojas não quer escolher hex. */
const PALETAS = [
  { nome: 'Papel', fundo: '#FBF8F3' },
  { nome: 'Branco', fundo: '#FFFFFF' },
  { nome: 'Tinta', fundo: '#2C2A6B' },
  { nome: 'Grafite', fundo: '#2A2724' },
  { nome: 'Terracota', fundo: '#E0533D' },
  { nome: 'Verde mata', fundo: '#1F7A55' },
  { nome: 'Areia', fundo: '#E8D9C0' },
  { nome: 'Céu', fundo: '#CFE3F5' },
];

const ALINHAMENTOS = [
  { valor: 'left' as const, rotulo: 'Alinhar à esquerda', icone: '⯇' },
  { valor: 'center' as const, rotulo: 'Centralizar', icone: '≡' },
  { valor: 'right' as const, rotulo: 'Alinhar à direita', icone: '⯈' },
];

const FORMATOS_ACEITOS = 'image/png,image/jpeg,image/gif,image/webp,image/svg+xml';

function BibliotecaDeImagens({
  biblioteca,
  setBiblioteca,
  desabilitado,
  aoInserir,
  aoErro,
}: {
  biblioteca: Asset[];
  setBiblioteca: React.Dispatch<React.SetStateAction<Asset[]>>;
  desabilitado: boolean;
  aoInserir: (asset: Asset) => void;
  aoErro: (mensagem: string) => void;
}) {
  const [enviando, setEnviando] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const enviar = async (arquivos: FileList | null) => {
    if (!arquivos?.length) return;
    setEnviando(true);
    try {
      for (const arquivo of Array.from(arquivos)) {
        const asset = await imagens.enviar(arquivo);
        setBiblioteca((atual) => [asset, ...atual]);
      }
    } catch (e) {
      aoErro(e instanceof ErroApi ? e.message : 'Não deu para enviar a imagem.');
    } finally {
      setEnviando(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  const remover = async (asset: Asset) => {
    try {
      await imagens.remover(asset.id);
      setBiblioteca((atual) => atual.filter((a) => a.id !== asset.id));
    } catch (e) {
      aoErro(e instanceof ErroApi ? e.message : 'Não deu para remover.');
    }
  };

  return (
    <section className="cartela p-4">
      <h3 className="font-display text-sm font-bold uppercase tracking-wider text-grafite/70">
        Imagens
      </h3>

      <input
        ref={inputRef}
        type="file"
        accept={FORMATOS_ACEITOS}
        multiple
        className="hidden"
        onChange={(e) => void enviar(e.target.files)}
      />

      <button
        type="button"
        className="btn-secundario mt-3 w-full text-sm"
        disabled={desabilitado || enviando}
        onClick={() => inputRef.current?.click()}
      >
        {enviando ? 'Enviando…' : 'Enviar imagem'}
      </button>
      <p className="mt-1 text-xs text-grafite/50">
        PNG, JPEG, GIF, WEBP ou SVG · até 2 MB
      </p>

      {biblioteca.length > 0 && (
        <ul className="mt-3 grid grid-cols-3 gap-2">
          {biblioteca.map((asset) => (
            <li key={asset.id} className="group relative">
              <button
                type="button"
                disabled={desabilitado}
                onClick={() => aoInserir(asset)}
                title={`Inserir ${asset.original_name}`}
                className="flex aspect-square w-full items-center justify-center overflow-hidden rounded-lg border border-papel-borda bg-papel-sombra/40 p-1 transition hover:border-tinta"
              >
                <img
                  src={urlDoAsset(asset.id)}
                  alt={asset.original_name}
                  className="max-h-full max-w-full object-contain"
                  loading="lazy"
                />
              </button>
              <button
                type="button"
                onClick={() => void remover(asset)}
                title="Remover da biblioteca"
                className="absolute -right-1 -top-1 hidden h-5 w-5 items-center justify-center rounded-full bg-carimbo text-xs text-white group-hover:flex"
              >
                <span aria-hidden="true">×</span>
                <span className="sr-only">Remover {asset.original_name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default Editor;

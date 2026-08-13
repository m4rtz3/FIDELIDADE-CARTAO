/**
 * Schema do design do cartão (o JSON do Canvas).
 *
 * ESPELHO de backend/app/schemas/design.py. Se mexer aqui, mexa lá.
 * O backend valida com Pydantic antes de gravar; estes tipos garantem que o
 * editor e o app do cliente falem exatamente a mesma língua.
 */

export type HexColor = string;

export interface BaseLayer {
  id: string;
  x: number;
  y: number;
  rotation?: number;
  opacity?: number;
  locked?: boolean;
}

export interface RectLayer extends BaseLayer {
  type: 'rect';
  width: number;
  height: number;
  fill: HexColor;
  stroke?: HexColor | null;
  strokeWidth?: number;
  cornerRadius?: number;
}

export interface EllipseLayer extends BaseLayer {
  type: 'ellipse';
  radiusX: number;
  radiusY: number;
  fill: HexColor;
  stroke?: HexColor | null;
  strokeWidth?: number;
}

export interface TextLayer extends BaseLayer {
  type: 'text';
  text: string;
  fontSize?: number;
  fontFamily?: string;
  fontWeight?: number;
  fill?: HexColor;
  align?: 'left' | 'center' | 'right';
  width?: number | null;
}

export interface ImageLayer extends BaseLayer {
  type: 'image';
  /** Asset hospedado por nós. Nunca URL externa arbitrária. */
  assetId: string;
  width: number;
  height: number;
  cornerRadius?: number;
}

export type StampShape = 'circle' | 'square' | 'rounded' | 'star' | 'heart';

export interface StampGridLayer extends BaseLayer {
  type: 'stampGrid';
  columns?: number;
  cellSize?: number;
  gap?: number;
  shape?: StampShape;
  emptyFill?: HexColor;
  emptyStroke?: HexColor;
  filledFill?: HexColor;
  filledIcon?: string | null;
  /** Mensagem/valor por quadrado: { "3": "Brinde!", "10": "R$ 50" } */
  cellLabels?: Record<string, string>;
  labelFill?: HexColor;
}

export type Layer =
  | RectLayer
  | EllipseLayer
  | TextLayer
  | ImageLayer
  | StampGridLayer;

export type LayerType = Layer['type'];

export interface Canvas {
  width: number;
  height: number;
  background: HexColor;
  cornerRadius?: number;
}

export interface CardDesign {
  version: 1;
  canvas: Canvas;
  layers: Layer[];
}

/**
 * Fontes oferecidas no editor.
 *
 * Lista curada, não campo livre: cada uma precisa estar carregada no CSS dos
 * DOIS apps, senão o cartão renderiza bonito no editor da loja e quebra no
 * celular do cliente. Para adicionar, inclua também no @import do index.css.
 */
export const FONTES = [
  // Sem serifa — legíveis em qualquer tamanho
  { valor: 'Inter', rotulo: 'Inter', grupo: 'Sem serifa' },
  { valor: 'Archivo', rotulo: 'Archivo', grupo: 'Sem serifa' },
  { valor: 'Poppins', rotulo: 'Poppins', grupo: 'Sem serifa' },
  { valor: 'Montserrat', rotulo: 'Montserrat', grupo: 'Sem serifa' },
  { valor: 'Nunito', rotulo: 'Nunito', grupo: 'Sem serifa' },
  { valor: 'Work Sans', rotulo: 'Work Sans', grupo: 'Sem serifa' },

  // Condensadas — cabem mais palavras na mesma largura
  { valor: 'Oswald', rotulo: 'Oswald', grupo: 'Condensada' },
  { valor: 'Bebas Neue', rotulo: 'Bebas Neue', grupo: 'Condensada' },
  { valor: 'Anton', rotulo: 'Anton', grupo: 'Condensada' },

  // Com serifa — ar mais tradicional
  { valor: 'Playfair Display', rotulo: 'Playfair Display', grupo: 'Com serifa' },
  { valor: 'Merriweather', rotulo: 'Merriweather', grupo: 'Com serifa' },
  { valor: 'Lora', rotulo: 'Lora', grupo: 'Com serifa' },
  { valor: 'Bitter', rotulo: 'Bitter', grupo: 'Com serifa' },

  // Display e manuscritas — para o nome da loja, não para texto corrido
  { valor: 'Lobster', rotulo: 'Lobster', grupo: 'Display' },
  { valor: 'Pacifico', rotulo: 'Pacifico', grupo: 'Display' },
  { valor: 'Caveat', rotulo: 'Caveat', grupo: 'Display' },
  { valor: 'Permanent Marker', rotulo: 'Permanent Marker', grupo: 'Display' },
  { valor: 'Righteous', rotulo: 'Righteous', grupo: 'Display' },

  // Monoespaçada — números alinhados
  { valor: 'JetBrains Mono', rotulo: 'JetBrains Mono', grupo: 'Monoespaçada' },
  { valor: 'Roboto Mono', rotulo: 'Roboto Mono', grupo: 'Monoespaçada' },
] as const;

/** Grupos na ordem em que aparecem no seletor. */
export const GRUPOS_DE_FONTE = [
  'Sem serifa',
  'Condensada',
  'Com serifa',
  'Display',
  'Monoespaçada',
] as const;

export type FonteDisponivel = (typeof FONTES)[number]['valor'];

export const DEFAULT_CANVAS: Canvas = {
  width: 640,
  height: 400,
  background: '#ffffff',
  cornerRadius: 16,
};

export function defaultDesign(stampGoal = 10): CardDesign {
  return {
    version: 1,
    canvas: { ...DEFAULT_CANVAS },
    layers: [
      {
        type: 'text',
        id: 'titulo',
        x: 32,
        y: 32,
        text: 'Cartão Fidelidade',
        fontSize: 28,
        fontWeight: 700,
        fill: '#111111',
      },
      {
        type: 'text',
        id: 'premio',
        x: 32,
        y: 72,
        text: 'Complete e ganhe seu prêmio',
        fontSize: 14,
        fill: '#71717a',
      },
      {
        type: 'stampGrid',
        id: 'selos',
        x: 32,
        y: 120,
        columns: stampGoal % 5 === 0 ? 5 : 4,
        cellSize: 48,
        gap: 8,
        shape: 'circle',
      },
    ],
  };
}

/** Ordem de empilhamento é a ordem do array: o último desenha por cima. */
export function moveLayer(design: CardDesign, id: string, delta: number): CardDesign {
  const index = design.layers.findIndex((l) => l.id === id);
  if (index < 0) return design;
  const target = Math.max(0, Math.min(design.layers.length - 1, index + delta));
  if (target === index) return design;
  const layers = [...design.layers];
  const [moved] = layers.splice(index, 1);
  layers.splice(target, 0, moved);
  return { ...design, layers };
}

export function updateLayer(
  design: CardDesign,
  id: string,
  patch: Partial<Layer>,
): CardDesign {
  return {
    ...design,
    layers: design.layers.map((l) =>
      l.id === id ? ({ ...l, ...patch } as Layer) : l,
    ),
  };
}

export function removeLayer(design: CardDesign, id: string): CardDesign {
  return { ...design, layers: design.layers.filter((l) => l.id !== id) };
}

export function addLayer(design: CardDesign, layer: Layer): CardDesign {
  return { ...design, layers: [...design.layers, layer] };
}

export function findStampGrid(design: CardDesign): StampGridLayer | undefined {
  return design.layers.find((l): l is StampGridLayer => l.type === 'stampGrid');
}

export function newLayerId(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 8)}`;
}

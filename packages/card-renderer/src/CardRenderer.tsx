/**
 * Renderer do cartão. UMA implementação, três usos: editor da loja,
 * carteira do cliente e preview/impressão.
 *
 * Desenha em SVG puro (nada de Konva aqui) porque o mesmo componente precisa
 * rodar no canvas do editor, num card responsivo no celular e num PDF.
 * O viewBox faz a escala; o layout nunca muda entre os contextos.
 */

import React from 'react';
import type {
  CardDesign,
  EllipseLayer,
  ImageLayer,
  Layer,
  RectLayer,
  StampGridLayer,
  StampShape,
  TextLayer,
} from './schema';

export interface CardRendererProps {
  design: CardDesign;
  /** Quantos selos já foram carimbados. */
  stamps?: number;
  /** Meta de selos — vem da regra, não do design (fonte única de verdade). */
  stampGoal?: number;
  /** Resolve assetId -> URL. O app injeta; o renderer não conhece a API. */
  resolveAsset?: (assetId: string) => string;
  className?: string;
  /** No editor: destaca a camada selecionada e emite cliques. */
  selectedLayerId?: string | null;
  onLayerClick?: (id: string) => void;
  /** Marca d'água de rascunho. */
  watermark?: string | null;
}

/**
 * Garante um número utilizável.
 *
 * O design vem do banco e passa pelo editor, onde um campo vazio vira 0 e uma
 * divisão por 0 vira Infinity ou NaN. O SVG não perdoa: `translate(NaN, ...)`,
 * `width="-8"` e `height="Infinity"` derrubam o render inteiro. Sanear aqui
 * protege o cartão do cliente de qualquer design malformado, venha de onde vier.
 */
function num(valor: unknown, padrao: number, minimo = 0): number {
  const n = Number(valor);
  if (!Number.isFinite(n)) return padrao;
  return Math.max(minimo, n);
}

const shapePath = (shape: StampShape, size: number): React.ReactNode => {
  const r = size / 2;
  switch (shape) {
    case 'square':
      return <rect width={size} height={size} />;
    case 'rounded':
      return <rect width={size} height={size} rx={size * 0.22} />;
    case 'star': {
      const pts: string[] = [];
      for (let i = 0; i < 10; i++) {
        const radius = i % 2 === 0 ? r : r * 0.45;
        const angle = (Math.PI / 5) * i - Math.PI / 2;
        pts.push(`${r + radius * Math.cos(angle)},${r + radius * Math.sin(angle)}`);
      }
      return <polygon points={pts.join(' ')} />;
    }
    case 'heart': {
      const d = `M ${r},${size * 0.85} C ${-size * 0.05},${size * 0.5} ${size * 0.1},${size * 0.1} ${r},${size * 0.3} C ${size * 0.9},${size * 0.1} ${size * 1.05},${size * 0.5} ${r},${size * 0.85} Z`;
      return <path d={d} />;
    }
    case 'circle':
    default:
      return <circle cx={r} cy={r} r={r} />;
  }
};

function StampGrid({
  layer,
  stamps,
  goal,
}: {
  layer: StampGridLayer;
  stamps: number;
  goal: number;
}) {
  // columns nunca pode ser 0: `i % 0` e NaN e `i / 0` e Infinity.
  const columns = Math.max(1, Math.round(num(layer.columns, 5, 1)));
  const size = Math.max(1, num(layer.cellSize, 48, 1));
  const gap = num(layer.gap, 8);
  const shape = layer.shape ?? 'circle';
  const labels = layer.cellLabels ?? {};
  const total = Math.max(0, Math.min(100, Math.round(num(goal, 10))));

  return (
    <>
      {Array.from({ length: total }, (_, i) => {
        const filled = i < stamps;
        const col = i % columns;
        const row = Math.floor(i / columns);
        const cx = col * (size + gap);
        const cy = row * (size + gap + (Object.keys(labels).length ? 14 : 0));
        const label = labels[String(i + 1)];

        return (
          <g key={i} transform={`translate(${cx}, ${cy})`}>
            <g
              fill={filled ? (layer.filledFill ?? '#16a34a') : (layer.emptyFill ?? '#ffffff')}
              stroke={filled ? 'none' : (layer.emptyStroke ?? '#d4d4d8')}
              strokeWidth={1.5}
            >
              {shapePath(shape, size)}
            </g>
            {filled && layer.filledIcon ? (
              <text
                x={size / 2}
                y={size / 2}
                textAnchor="middle"
                dominantBaseline="central"
                fontSize={size * 0.5}
              >
                {layer.filledIcon}
              </text>
            ) : null}
            {!filled ? (
              <text
                x={size / 2}
                y={size / 2}
                textAnchor="middle"
                dominantBaseline="central"
                fontSize={size * 0.32}
                fill={layer.emptyStroke ?? '#d4d4d8'}
                fontWeight={600}
              >
                {i + 1}
              </text>
            ) : null}
            {label ? (
              <text
                x={size / 2}
                y={size + 11}
                textAnchor="middle"
                fontSize={10}
                fill={layer.labelFill ?? '#52525b'}
                fontWeight={600}
              >
                {label}
              </text>
            ) : null}
          </g>
        );
      })}
    </>
  );
}

function LayerNode({
  layer,
  stamps,
  goal,
  resolveAsset,
}: {
  layer: Layer;
  stamps: number;
  goal: number;
  resolveAsset?: (id: string) => string;
}) {
  switch (layer.type) {
    case 'rect': {
      const l = layer as RectLayer;
      return (
        <rect
          width={num(l.width, 1, 1)}
          height={num(l.height, 1, 1)}
          fill={l.fill}
          stroke={l.stroke ?? undefined}
          strokeWidth={num(l.strokeWidth, 0)}
          rx={num(l.cornerRadius, 0)}
        />
      );
    }
    case 'ellipse': {
      const l = layer as EllipseLayer;
      const rx = num(l.radiusX, 1, 1);
      const ry = num(l.radiusY, 1, 1);
      return (
        <ellipse
          cx={rx}
          cy={ry}
          rx={rx}
          ry={ry}
          fill={l.fill}
          stroke={l.stroke ?? undefined}
          strokeWidth={num(l.strokeWidth, 0)}
        />
      );
    }
    case 'text': {
      const l = layer as TextLayer;
      const anchor =
        l.align === 'center' ? 'middle' : l.align === 'right' ? 'end' : 'start';
      const largura = l.width ? num(l.width, 0, 0) : 0;
      const tamanho = num(l.fontSize, 16, 1);
      const dx = l.align === 'center' ? largura / 2 : l.align === 'right' ? largura : 0;
      return (
        <text
          x={dx}
          y={tamanho * 0.9}
          fontSize={tamanho}
          fontFamily={`'${l.fontFamily ?? 'Inter'}', system-ui, sans-serif`}
          fontWeight={l.fontWeight ?? 400}
          fill={l.fill ?? '#111111'}
          textAnchor={anchor}
        >
          {l.text}
        </text>
      );
    }
    case 'image': {
      const l = layer as ImageLayer;
      const href = resolveAsset?.(l.assetId);
      const larguraImg = num(l.width, 1, 1);
      const alturaImg = num(l.height, 1, 1);
      if (!href) {
        // Placeholder: no editor a imagem some se o asset não resolveu, e a
        // pessoa fica sem entender por quê.
        return (
          <g>
            <rect width={larguraImg} height={alturaImg} fill="#f4f4f5" rx={num(l.cornerRadius, 0)} />
            <text
              x={larguraImg / 2}
              y={alturaImg / 2}
              textAnchor="middle"
              dominantBaseline="central"
              fontSize={12}
              fill="#a1a1aa"
            >
              imagem
            </text>
          </g>
        );
      }
      return (
        <image
          href={href}
          width={larguraImg}
          height={alturaImg}
          preserveAspectRatio="xMidYMid slice"
        />
      );
    }
    case 'stampGrid':
      return <StampGrid layer={layer as StampGridLayer} stamps={stamps} goal={goal} />;
    default:
      return null;
  }
}

export function CardRenderer({
  design,
  stamps = 0,
  stampGoal,
  resolveAsset,
  className,
  selectedLayerId,
  onLayerClick,
  watermark,
}: CardRendererProps) {
  const { layers } = design;
  const canvas = {
    ...design.canvas,
    width: Math.max(1, num(design.canvas?.width, 640, 1)),
    height: Math.max(1, num(design.canvas?.height, 400, 1)),
    background: design.canvas?.background ?? '#ffffff',
    cornerRadius: num(design.canvas?.cornerRadius, 16),
  };
  const goal = Math.max(1, Math.round(num(stampGoal, 10, 1)));
  const feitos = Math.max(0, Math.round(num(stamps, 0)));

  return (
    <svg
      viewBox={`0 0 ${canvas.width} ${canvas.height}`}
      className={className}
      role="img"
      aria-label="Cartão fidelidade"
      style={{ display: 'block', width: '100%', height: 'auto' }}
    >
      <defs>
        <clipPath id="card-clip">
          <rect
            width={canvas.width}
            height={canvas.height}
            rx={canvas.cornerRadius ?? 0}
          />
        </clipPath>
      </defs>

      <g clipPath="url(#card-clip)">
        <rect width={canvas.width} height={canvas.height} fill={canvas.background} />

        {layers.map((layer) => (
          <g
            key={layer.id}
            transform={`translate(${num(layer.x, 0, -Infinity)}, ${num(layer.y, 0, -Infinity)}) rotate(${num(layer.rotation, 0, -Infinity)})`}
            opacity={Math.min(1, num(layer.opacity, 1))}
            onClick={onLayerClick ? () => onLayerClick(layer.id) : undefined}
            style={onLayerClick ? { cursor: 'pointer' } : undefined}
          >
            <LayerNode
              layer={layer}
              stamps={feitos}
              goal={goal}
              resolveAsset={resolveAsset}
            />
          </g>
        ))}

        {watermark ? (
          <text
            x={canvas.width / 2}
            y={canvas.height / 2}
            textAnchor="middle"
            dominantBaseline="central"
            fontSize={48}
            fontWeight={800}
            fill="#000000"
            opacity={0.06}
            transform={`rotate(-20, ${canvas.width / 2}, ${canvas.height / 2})`}
          >
            {watermark}
          </text>
        ) : null}
      </g>

      {selectedLayerId
        ? layers
            .filter((l) => l.id === selectedLayerId)
            .map((l) => (
              <SelectionBox key={l.id} layer={l} goal={goal} />
            ))
        : null}
    </svg>
  );
}

/** Contorno da camada selecionada no editor. */
function SelectionBox({ layer, goal }: { layer: Layer; goal: number }) {
  const box = layerBounds(layer, goal);
  return (
    <rect
      x={num(layer.x, 0, -Infinity) + box.x - 4}
      y={num(layer.y, 0, -Infinity) + box.y - 4}
      width={Math.max(1, box.width + 8)}
      height={Math.max(1, box.height + 8)}
      fill="none"
      stroke="#6366f1"
      strokeWidth={2}
      strokeDasharray="6 4"
      rx={4}
      pointerEvents="none"
    />
  );
}

/** Caixa aproximada de cada camada — usada para seleção e drag. */
export function layerBounds(
  layer: Layer,
  goal = 10,
): { x: number; y: number; width: number; height: number } {
  switch (layer.type) {
    case 'rect':
    case 'image':
      return { x: 0, y: 0, width: num(layer.width, 1, 1), height: num(layer.height, 1, 1) };
    case 'ellipse':
      return {
        x: 0,
        y: 0,
        width: num(layer.radiusX, 1, 1) * 2,
        height: num(layer.radiusY, 1, 1) * 2,
      };
    case 'text': {
      const size = num(layer.fontSize, 16, 1);
      // Aproximação: 0.58em por caractere cobre bem Inter em pesos normais.
      const width = layer.width ? num(layer.width, 1, 1) : layer.text.length * size * 0.58;
      return { x: 0, y: 0, width: Math.max(1, width), height: size * 1.3 };
    }
    case 'stampGrid': {
      const columns = Math.max(1, Math.round(num(layer.columns, 5, 1)));
      const size = Math.max(1, num(layer.cellSize, 48, 1));
      const gap = num(layer.gap, 8);
      const hasLabels = Object.keys(layer.cellLabels ?? {}).length > 0;
      const total = Math.max(1, Math.round(num(goal, 10, 1)));
      const rows = Math.max(1, Math.ceil(total / columns));
      return {
        x: 0,
        y: 0,
        width: columns * size + (columns - 1) * gap,
        height: rows * (size + (hasLabels ? 14 : 0)) + (rows - 1) * gap,
      };
    }
    default:
      return { x: 0, y: 0, width: 0, height: 0 };
  }
}

export default CardRenderer;

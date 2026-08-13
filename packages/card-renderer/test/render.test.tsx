/**
 * O renderer nao pode gerar SVG invalido, venha o design de onde vier.
 *
 *     npx tsx packages/card-renderer/test/render.test.tsx
 *
 * Motivacao: um campo numerico vazio no editor virava 0, e `columns = 0` fazia
 * `i % 0` dar NaN e `i / 0` dar Infinity. O navegador cuspia centenas de
 * "Expected number, translate(NaN, NaN)" e o cartao sumia da tela. O design
 * vem do banco, entao o renderer precisa se defender sozinho.
 */

import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

import { CardRenderer, layerBounds } from '../src/index';

const CAMADAS_QUEBRADAS: Record<string, any> = {
  'columns = 0 (campo limpo)': { type: 'stampGrid', id: 'g', x: 32, y: 120, columns: 0, cellSize: 48, gap: 8 },
  'columns = NaN': { type: 'stampGrid', id: 'g', x: 32, y: 120, columns: NaN },
  'cellSize = 0': { type: 'stampGrid', id: 'g', x: 32, y: 120, columns: 5, cellSize: 0 },
  'x/y = NaN': { type: 'stampGrid', id: 'g', x: NaN, y: NaN, columns: 5 },
  'rect sem dimensao': { type: 'rect', id: 'r', x: 10, y: 10, width: 0, height: 0, fill: '#000' },
  'rect com dimensao negativa': { type: 'rect', id: 'r', x: 10, y: 10, width: -50, height: -50, fill: '#000' },
  'ellipse com raio 0': { type: 'ellipse', id: 'e', x: 10, y: 10, radiusX: 0, radiusY: 0, fill: '#000' },
  'text com fontSize 0': { type: 'text', id: 't', x: 10, y: 10, text: 'oi', fontSize: 0 },
  'image sem dimensao': { type: 'image', id: 'i', x: 0, y: 0, assetId: 'a', width: 0, height: 0 },
};

const METAS = [14, 0, NaN, -3];

let falhas = 0;

function check(rotulo: string, condicao: boolean, extra = ''): void {
  console.log((condicao ? '  [ok] ' : '  [FALHOU] ') + rotulo + (condicao ? '' : `  ${extra}`));
  if (!condicao) falhas++;
}

console.log('\n== Design malformado nao gera SVG invalido ==');
for (const [rotulo, layer] of Object.entries(CAMADAS_QUEBRADAS)) {
  let problema = '';
  for (const goal of METAS) {
    const design: any = {
      version: 1,
      canvas: { width: 640, height: 400, background: '#fff', cornerRadius: 16 },
      layers: [layer],
    };
    try {
      const html = renderToStaticMarkup(
        React.createElement(CardRenderer, { design, stamps: 5, stampGoal: goal }),
      );
      if (/NaN|Infinity|="-\d/.test(html)) {
        problema = html.match(/[^"]*(?:NaN|Infinity|="-\d)[^"]*/)?.[0]?.slice(0, 60) ?? 'valor invalido';
      }
    } catch (e: any) {
      problema = `exception: ${e.message}`;
    }

    const box = layerBounds(layer, goal);
    if (![box.x, box.y, box.width, box.height].every(Number.isFinite) || box.width < 0 || box.height < 0) {
      problema = `layerBounds -> ${JSON.stringify(box)}`;
    }
  }
  check(rotulo, problema === '', problema);
}

console.log('\n== Cartao valido continua correto ==');
const design: any = {
  version: 1,
  canvas: { width: 640, height: 400, background: '#FBF8F3', cornerRadius: 16 },
  layers: [
    { type: 'text', id: 't', x: 32, y: 32, text: 'Cartao', fontSize: 28, fontWeight: 700 },
    { type: 'stampGrid', id: 'g', x: 32, y: 120, columns: 5, cellSize: 48, gap: 8, filledFill: '#16a34a' },
  ],
};
const html = renderToStaticMarkup(
  React.createElement(CardRenderer, { design, stamps: 5, stampGoal: 14 }),
);
check('desenha os 14 quadrados', (html.match(/<circle/g) || []).length === 14);
check('marca 5 como carimbados', (html.match(/#16a34a/g) || []).length === 5);
check('aplica a cor de fundo', html.includes('#FBF8F3'));
check('mantem o texto', html.includes('Cartao'));
check('nenhum valor invalido no SVG', !/NaN|Infinity/.test(html));

console.log();
if (falhas) {
  console.log(`${falhas} verificacao(oes) falharam.`);
  process.exit(1);
}
console.log('Todas as verificacoes passaram.');

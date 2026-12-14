// Надпись рубрики загадки поверх плана: шрифт шапки канала, по середине кадра сверху. На бумаге сводки буквы темнеют
// до туши, а тень уходит: кремовое по бумаге не видно.
import { tone } from './diorama/summary.js';
import { DISPLAY, H, W, fit, measurer } from './kit.js';

const CAPTION = { px: 112, width: 0.64, top: 0.2 }; // кегль, наибольшая ширина и середина — доли кадра
const CREAM = '#efe9da'; // буквы шапки канала
const SHADOW = 0.85; // непрозрачность чёрной тени

/**
 * Где и каким кеглем надпись; не влезает в ширину кеглем не мельче smallest — ошибка.
 * @param {string} text
 * @param {number} smallest
 * @param {(text: string, size: number) => number} [measure] ширина текста кеглем size; по умолчанию — шрифтом шапки
 */
export function layoutCaption(text, smallest, measure = measurer(DISPLAY)) {
  const size = fit(text, W * CAPTION.width, CAPTION.px, smallest, measure);
  const half = measure(text, size) / 2;
  // надпись — по середине строки: кегль вверх и вниз от неё — с запасом на выносные элементы
  const box = /** @type {[number, number, number, number]} */ ([W / 2 - half, H * CAPTION.top - size / 2, W / 2 + half, H * CAPTION.top + size / 2]);
  return { text, size, x: W / 2, y: H * CAPTION.top, box };
}

/**
 * @param {CanvasRenderingContext2D} g
 * @param {ReturnType<typeof layoutCaption>} caption
 * @param {{ ink: string, k: number }} [paper] бумага сводки: насколько легла и цвет туши
 */
export function writeCaption(g, { text, size, x, y }, paper) {
  const k = paper?.k ?? 0;
  g.save();
  g.font = `${size}px "${DISPLAY}"`;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.shadowColor = `rgba(0,0,0,${SHADOW * (1 - k)})`;
  g.shadowBlur = size * 0.35;
  g.fillStyle = paper && k > 0 ? tone(paper.ink, CREAM, k) : CREAM;
  g.fillText(text, x, y);
  g.restore();
}

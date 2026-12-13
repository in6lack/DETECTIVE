// Надпись рубрики загадки поверх плана: шрифт шапки канала, по середине кадра сверху.
import { DISPLAY, H, W, fit, measurer } from './kit.js';

const CAPTION = { px: 112, width: 0.64, top: 0.2 }; // кегль, наибольшая ширина и середина — доли кадра
const CREAM = '#efe9da'; // буквы шапки канала
const SHADOW = 'rgba(0,0,0,0.85)';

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

/** @type {(g: CanvasRenderingContext2D, caption: ReturnType<typeof layoutCaption>) => void} */
export function writeCaption(g, { text, size, x, y }) {
  g.save();
  g.font = `${size}px "${DISPLAY}"`;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.shadowColor = SHADOW;
  g.shadowBlur = size * 0.35;
  g.fillStyle = CREAM;
  g.fillText(text, x, y);
  g.restore();
}

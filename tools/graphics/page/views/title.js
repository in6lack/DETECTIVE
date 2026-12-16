// Надпись во весь кадр: заставка и конец.
import { DISPLAY, H, INK, SANS, W, fit, lerp, makeCanvas, passed, smooth } from '../kit.js';
import { loadPaper, oldFilm, paper } from '../paper.js';

/** @import { Draw, TitleView } from '../types.js' */
/** @typedef {{ size: number, y: number, spacing: number }} Caption */

const ROOM = 1560; // ширина надписи
const TITLE = { size: 150, y: 590 };
const ABOVE = { size: 54, y: 390, spacing: 14 };
const BELOW = { size: 44, y: 740, spacing: 10 };
const RULE = { y: 650, height: 5 };
const ZOOM = 0.04;
/** @param {number} size */
const TITLE_FONT = (size) => `${size}px "${DISPLAY}"`;
/** @param {number} size */
const CAPTION_FONT = (size) => `600 ${size}px "${SANS}"`;

/**
 * @param {TitleView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  const measure = measured();
  const title = fit(view.title, ROOM, TITLE.size, view.smallest, (text, size) => measure(text, size, TITLE_FONT, 0));
  const width = measure(view.title, title, TITLE_FONT, 0);
  const captions = /** @type {[string | null, Caption][]} */ ([[view.above, ABOVE], [view.below, BELOW]]).flatMap(([text, style]) => {
    if (!text) return [];
    const size = fit(text.toUpperCase(), ROOM, style.size, view.smallest, (line, px) => measure(line, px, CAPTION_FONT, style.spacing));
    return [{ text: text.toUpperCase(), style, size }];
  });
  return (g, frame) => {
    paper(g);
    const zoom = lerp(1, 1 + ZOOM, smooth(passed(frame, 0, view.length - 1)));
    g.save();
    g.translate(W / 2, H / 2);
    g.scale(zoom, zoom);
    g.translate(0, -H / 2);
    g.fillStyle = INK;
    g.textAlign = 'center';
    g.font = TITLE_FONT(title);
    g.fillText(view.title, 0, TITLE.y);
    if (view.below) g.fillRect(-width / 2, RULE.y, width, RULE.height);
    for (const { text, style, size } of captions) {
      g.font = CAPTION_FONT(size);
      g.letterSpacing = `${style.spacing}px`;
      g.fillText(text, style.spacing / 2, style.y);
      g.letterSpacing = '0px';
    }
    g.restore();
    oldFilm(g, frame, fps);
  };
}

/** Ширина надписи шрифтом font с разрядкой spacing. */
function measured() {
  const g = /** @type {CanvasRenderingContext2D} */ (makeCanvas(1, 1).getContext('2d'));
  /** @type {(text: string, size: number, font: (size: number) => string, spacing: number) => number} */
  return (text, size, font, spacing) => {
    g.font = font(size);
    return g.measureText(text).width + spacing * text.length;
  };
}

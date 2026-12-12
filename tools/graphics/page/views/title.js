// Надпись во весь кадр: заставка и конец.
import { DISPLAY, H, INK, SANS, W, lerp, passed, smooth } from '../kit.js';
import { loadPaper, oldFilm, paper } from '../paper.js';

/** @import { Draw, TitleView } from '../types.js' */

const ROOM = 1560; // ширина надписи
const TITLE = { size: 150, y: 590 };
const ABOVE = { size: 54, y: 390, spacing: 14 };
const BELOW = { size: 44, y: 740, spacing: 10 };
const RULE = { y: 650, height: 5 };
const ZOOM = 0.04;

/**
 * @param {TitleView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  return (g, frame) => {
    paper(g);
    const zoom = lerp(1, 1 + ZOOM, smooth(passed(frame, 0, view.length - 1)));
    g.save();
    g.translate(W / 2, H / 2);
    g.scale(zoom, zoom);
    g.translate(0, -H / 2);
    g.fillStyle = INK;
    g.textAlign = 'center';
    g.font = `${TITLE.size}px "${DISPLAY}"`;
    const width = g.measureText(view.title).width;
    const fit = Math.min(1, ROOM / width);
    g.font = `${TITLE.size * fit}px "${DISPLAY}"`;
    g.fillText(view.title, 0, TITLE.y);
    if (view.below) g.fillRect((-width * fit) / 2, RULE.y, width * fit, RULE.height);
    if (view.above) caption(g, view.above, ABOVE);
    if (view.below) caption(g, view.below, BELOW);
    g.restore();
    oldFilm(g, frame, fps);
  };
}

/** @type {(g: CanvasRenderingContext2D, text: string, style: { size: number, y: number, spacing: number }) => void} */
function caption(g, text, { size, y, spacing }) {
  g.font = `600 ${size}px "${SANS}"`;
  g.letterSpacing = `${spacing}px`;
  g.fillText(text.toUpperCase(), spacing / 2, y);
  g.letterSpacing = '0px';
}

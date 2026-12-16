// Обложка серии (docs/ARCHIVE/TZ-release.md, US-2): иллюстрация во весь кадр с затушёванными лицами; если у варианта есть
// слова — внизу полоса бумаги с чертой поверху и словами шрифтом заставки, последний знак вопроса — красный; если есть
// пометка — она вверху слева на красной плашке.
import { loadDrawing } from '../drawing.js';
import { DISPLAY, H, INK, RED, SANS, W, fit, measurer } from '../kit.js';
import { loadPaper, oldFilm, paper } from '../paper.js';
import { framing } from './picture.js';

/** @import { CoverView, Draw } from '../types.js' */
/** @typedef {import('../kit.js').Measure} Measure */

const BAND = { height: 270, rule: 6 }; // полоса бумаги внизу и черта над ней
const WORDS = { px: 150, margin: 90 }; // слова: наибольший кегль и поле слева
const TAG = { px: 56, spacing: 8, x: 64, y: 60, padX: 30, padY: 16, room: 0.5 }; // пометка; room — доля ширины кадра
const MARK = '?'; // красный, если слова им кончаются
const CREAM = '#efe9da'; // буквы на плашке — как на шапке канала

/**
 * Где и каким кеглем слова на полосе. В правый нижний угол YouTube ставит плашку с длиной ролика, поэтому слова кончаются
 * левее неё: они стоят посередине, пока помещаются, длинные сдвигаются влево, а самые длинные ещё и ужимаются, но не
 * мельче smallest.
 * @param {string} words
 * @param {number} smallest
 * @param {number} badge доля ширины кадра справа, которую закрывает плашка
 * @param {Measure} [display] ширина надписи шрифтом заставки
 */
export function layoutWords(words, smallest, badge, display = measurer(DISPLAY)) {
  const right = W * (1 - badge);
  const size = fit(words, right - WORDS.margin, WORDS.px, smallest, display);
  const red = words.endsWith(MARK);
  const body = red ? words.slice(0, -MARK.length) : words;
  const width = display(words, size);
  const left = Math.min((W - width) / 2, right - width);
  const top = H - BAND.height;
  return {
    band: { y: top, height: BAND.height, rule: BAND.rule },
    text: { body, mark: red ? MARK : '', size, x: left, markX: left + display(body, size), y: top + (BAND.height + BAND.rule) / 2 },
  };
}

/**
 * Плашка с пометкой. Пометка не ужимается: длиннее плашки — ошибка.
 * @param {string} tag
 * @param {Measure} [sans] ширина надписи шрифтом пометки
 */
export function layoutTag(tag, sans = measurer(SANS)) {
  const label = tag.toUpperCase();
  const tagWidth = sans(label, TAG.px) + TAG.spacing * label.length;
  if (tagWidth > W * TAG.room) throw new Error(`пометка «${tag}» длиннее плашки: ${tagWidth.toFixed(0)} из ${W * TAG.room}`);
  return {
    text: label,
    size: TAG.px,
    spacing: TAG.spacing,
    box: { x: TAG.x, y: TAG.y, width: tagWidth + 2 * TAG.padX, height: TAG.px + 2 * TAG.padY },
  };
}

/**
 * @param {CoverView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  const image = await loadDrawing(view.image, view.faces);
  const words = view.words === null ? null : layoutWords(view.words, view.smallest, view.badge);
  const tag = view.tag === null ? null : layoutTag(view.tag);
  return (g, frame) => {
    const { x, y, width, height } = framing({ zoom: [view.zoom, view.zoom], focus: view.focus, length: 1 }, image.height / image.width, 0);
    g.drawImage(image, x, y, width, height);
    oldFilm(g, frame, fps);
    if (words) band(g, words);
    if (tag) plate(g, tag);
  };
}

/** @type {(g: CanvasRenderingContext2D, layout: ReturnType<typeof layoutWords>) => void} */
function band(g, { band: { y, height, rule }, text }) {
  g.save();
  g.beginPath();
  g.rect(0, y, W, height);
  g.clip();
  paper(g);
  g.restore();
  g.fillStyle = INK;
  g.fillRect(0, y, W, rule);
  g.font = `${text.size}px "${DISPLAY}"`;
  g.textAlign = 'left';
  g.textBaseline = 'middle';
  g.fillText(text.body, text.x, text.y);
  g.fillStyle = RED;
  g.fillText(text.mark, text.markX, text.y);
}

/** @type {(g: CanvasRenderingContext2D, tag: ReturnType<typeof layoutTag>) => void} */
function plate(g, { text, size, spacing, box }) {
  g.fillStyle = RED;
  g.fillRect(box.x, box.y, box.width, box.height);
  g.font = `600 ${size}px "${SANS}"`;
  g.letterSpacing = `${spacing}px`;
  g.textAlign = 'left';
  g.textBaseline = 'middle';
  g.fillStyle = CREAM;
  g.fillText(text, box.x + TAG.padX + spacing / 2, box.y + box.height / 2);
  g.letterSpacing = '0px';
}

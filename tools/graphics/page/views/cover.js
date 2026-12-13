// Обложка серии (docs/ARCHIVE/TZ-release.md, US-2): иллюстрация во весь кадр с затушёванными лицами, внизу полоса бумаги с
// чертой поверху и вопросом шрифтом заставки, последний знак вопроса — красный; вверху слева — пометка на красной плашке.
import { loadDrawing } from '../drawing.js';
import { DISPLAY, H, INK, RED, SANS, W, fit, measurer } from '../kit.js';
import { loadPaper, oldFilm, paper } from '../paper.js';
import { framing } from './picture.js';

/** @import { CoverView, Draw } from '../types.js' */
/** @typedef {import('../kit.js').Measure} Measure */

const BAND = { height: 270, rule: 6 }; // полоса бумаги внизу и черта над ней
const QUESTION = { px: 150, margin: 90 }; // вопрос: наибольший кегль и поля по бокам
const TAG = { px: 56, spacing: 8, x: 64, y: 60, padX: 30, padY: 16, room: 0.5 }; // пометка; room — доля ширины кадра
const MARK = '?'; // красный, если вопрос им кончается
const CREAM = '#efe9da'; // буквы на плашке — как на шапке канала
const WHOLE = { zoom: /** @type {[number, number]} */ ([1, 1]), focus: /** @type {[number, number]} */ ([0.5, 0.5]) };

/**
 * Где и каким кеглем вопрос и пометка. Вопрос ужимается до ширины кадра без полей, но не мельче smallest; пометка не
 * ужимается: длиннее плашки — ошибка.
 * @param {string} question
 * @param {string} tag
 * @param {number} smallest
 * @param {Measure} [display] ширина надписи шрифтом заставки
 * @param {Measure} [sans] ширина надписи шрифтом пометки
 */
export function layoutCover(question, tag, smallest, display = measurer(DISPLAY), sans = measurer(SANS)) {
  const size = fit(question, W - 2 * QUESTION.margin, QUESTION.px, smallest, display);
  const red = question.endsWith(MARK);
  const body = red ? question.slice(0, -MARK.length) : question;
  const width = display(question, size);
  const left = (W - width) / 2;
  const top = H - BAND.height;
  const label = tag.toUpperCase();
  const tagWidth = sans(label, TAG.px) + TAG.spacing * label.length;
  if (tagWidth > W * TAG.room) throw new Error(`пометка «${tag}» длиннее плашки: ${tagWidth.toFixed(0)} из ${W * TAG.room}`);
  return {
    band: { y: top, height: BAND.height, rule: BAND.rule },
    question: { body, mark: red ? MARK : '', size, x: left, markX: left + display(body, size), y: top + (BAND.height + BAND.rule) / 2 },
    tag: {
      text: label,
      size: TAG.px,
      spacing: TAG.spacing,
      box: { x: TAG.x, y: TAG.y, width: tagWidth + 2 * TAG.padX, height: TAG.px + 2 * TAG.padY },
    },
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
  const layout = layoutCover(view.question, view.tag, view.smallest);
  return (g, frame) => {
    const { x, y, width, height } = framing({ ...WHOLE, length: 1 }, image.height / image.width, 0);
    g.drawImage(image, x, y, width, height);
    oldFilm(g, frame, fps);
    band(g, layout);
    plate(g, layout.tag);
  };
}

/** @type {(g: CanvasRenderingContext2D, layout: ReturnType<typeof layoutCover>) => void} */
function band(g, { band: { y, height, rule }, question }) {
  g.save();
  g.beginPath();
  g.rect(0, y, W, height);
  g.clip();
  paper(g);
  g.restore();
  g.fillStyle = INK;
  g.fillRect(0, y, W, rule);
  g.font = `${question.size}px "${DISPLAY}"`;
  g.textAlign = 'left';
  g.textBaseline = 'middle';
  g.fillText(question.body, question.x, question.y);
  g.fillStyle = RED;
  g.fillText(question.mark, question.markX, question.y);
}

/** @type {(g: CanvasRenderingContext2D, tag: ReturnType<typeof layoutCover>['tag']) => void} */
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

// Документ дела во весь кадр: книга-разворот в линейку или страница печатной книги. Строки по имени можно обвести,
// отметить и взять крупно.
import { aim, look } from '../camera.js';
import { H, HAND, INK, LEDGER, PRINT, SCHOOL, TYPED, W, fit, lerp, makeCanvas, passed, random, smooth } from '../kit.js';
import { inkTick, loadPaper, oldFilm, paper, pencilCircle } from '../paper.js';
import { wrap } from './card.js';

/** @import { DocumentRow, DocumentView, Draw } from '../types.js' */
/** @import { Box } from '../camera.js' */
/** @import { Measure } from '../kit.js' */
/** @typedef {{ row: DocumentRow, box: Box, lines: string[], size: number }} Placed */

const FONTS = { kira: HAND, jimmy: LEDGER, hale: SCHOOL, typed: TYPED, print: PRINT };
const GRAPHITE = '#3b3732';
// Разворот: страницы, линейка, столбец сумм.
export const LEDGER_PAGE = { top: 170, bottom: 1000, left: 150, gutter: 70, step: 82, size: 66, sum: 230, rule: 'rgba(70,70,80,0.28)' };
// Страница карманной книги посреди кадра: её края, столбец текста, кегль и межстрочье, колонтитул.
export const PRINT_PAGE = { page: { x: 470, y: 30, width: 980, height: 1020 }, top: 230, left: 540, width: 840, size: 46, leading: 1.36, gap: 30, heading: 34, spacing: 10 };
const PAGE_FACE = { color: 'rgba(246,239,222,0.82)', shadow: 'rgba(40,28,15,0.4)', blur: 40 }; // светлее бумаги листа, зерно просвечивает
const SCRAWL = { words: 4, loops: 5, strokes: 2 }; // зачёркнутая строка: «слова» петлями и штрихи поверх
const ROW_ROOM = 16; // поля строки, когда её обводят или берут крупно

/**
 * @param {DocumentView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  const font = FONTS[view.hand];
  const measure = measurer(font);
  const placed = view.paper === 'ledger' ? ledger(view, measure) : printed(view, measure);
  const boxes = new Map(placed.filter((p) => p.row.name !== null).map((p) => [/** @type {string} */ (p.row.name), p.box]));
  const camera = view.close === null ? null : boxes.get(view.close) ?? null;
  if (view.close !== null && camera === null) throw new Error(`в документе нет строки ${view.close}`);
  const page = makeCanvas(W, H, (g) => {
    paper(g);
    if (view.paper === 'ledger') ruled(g);
    else {
      sheetOf(g);
      heading(g, view.heading);
    }
    placed.forEach((p, i) => (view.paper === 'ledger' ? entry(g, p, font, i) : article(g, p, font, measure)));
  });

  return (g, frame) => {
    g.save();
    look(g, aim(camera, frame, view.length));
    g.drawImage(page, 0, 0);
    view.events.forEach((event, i) => {
      const box = boxes.get(String(event.value));
      if (!box) return;
      const k = passed(frame, event.start, event.end);
      if (event.kind === 'circle') pencilCircle(g, [box.x + box.width / 2, box.y + box.height / 2, box.width * 0.56, box.height * 0.7], smooth(k), 17 + i);
      if (event.kind === 'tick') inkTick(g, [box.x + box.width + ROW_ROOM, box.y + box.height / 2], k);
    });
    g.restore();
    oldFilm(g, frame, fps);
  };
}

/** @param {string} font @returns {Measure} */
function measurer(font) {
  const g = /** @type {CanvasRenderingContext2D} */ (makeCanvas(1, 1).getContext('2d'));
  return (text, size) => {
    g.font = `${size}px "${font}"`;
    return g.measureText(text).width;
  };
}

/**
 * Строки разворота: первая половина — на левой странице, остальное — на правой.
 * @param {number} count
 * @returns {{ page: number, y: number }[]}
 */
export function ledgerRows(count) {
  const left = Math.ceil(count / 2);
  const step = Math.min(LEDGER_PAGE.step, (LEDGER_PAGE.bottom - LEDGER_PAGE.top) / Math.max(1, left - 1));
  return Array.from({ length: count }, (_, i) => {
    const page = Number(i >= left);
    return { page, y: LEDGER_PAGE.top + (i - page * left) * step };
  });
}

/** Левый край страницы разворота. @param {number} page */
function pageLeft(page) {
  return page === 0 ? LEDGER_PAGE.left : W / 2 + LEDGER_PAGE.gutter;
}

/** Ширина страницы разворота. */
function pageWidth() {
  return W / 2 - LEDGER_PAGE.gutter - LEDGER_PAGE.left;
}

/** @type {(view: DocumentView, measure: Measure) => Placed[]} */
function ledger(view, measure) {
  const room = pageWidth() - LEDGER_PAGE.sum;
  return ledgerRows(view.rows.length).map(({ page, y }, i) => {
    const row = view.rows[i];
    const text = row.text ?? '';
    const size = row.scrawl ? LEDGER_PAGE.size : fit(text, room, LEDGER_PAGE.size, view.smallest, measure);
    const width = row.scrawl ? room : measure(text, size) + (row.right ? LEDGER_PAGE.sum : 0);
    const box = { x: pageLeft(page) - ROW_ROOM, y: y - size * 0.85, width: width + 2 * ROW_ROOM, height: size * 1.25 };
    return { row, box, lines: [text], size };
  });
}

/** Линейка разворота и тень корешка. @param {CanvasRenderingContext2D} g */
function ruled(g) {
  g.save();
  const gutter = g.createLinearGradient(W / 2 - 90, 0, W / 2 + 90, 0);
  gutter.addColorStop(0, 'rgba(40,28,15,0)');
  gutter.addColorStop(0.5, 'rgba(40,28,15,0.45)');
  gutter.addColorStop(1, 'rgba(40,28,15,0)');
  g.fillStyle = gutter;
  g.fillRect(W / 2 - 90, 0, 180, H);
  g.strokeStyle = LEDGER_PAGE.rule;
  g.lineWidth = 2;
  const rows = ledgerRows(2 * Math.ceil((LEDGER_PAGE.bottom - LEDGER_PAGE.top) / LEDGER_PAGE.step + 1));
  for (const { page, y } of rows) {
    g.beginPath();
    g.moveTo(pageLeft(page) - 30, y + 12);
    g.lineTo(pageLeft(page) + pageWidth() + 20, y + 12);
    g.stroke();
  }
  for (const page of [0, 1]) {
    const x = pageLeft(page) + pageWidth() - LEDGER_PAGE.sum + 30;
    g.beginPath();
    g.moveTo(x, LEDGER_PAGE.top - 90);
    g.lineTo(x, LEDGER_PAGE.bottom + 40);
    g.stroke();
  }
  g.restore();
}

/**
 * Строка книги: текст и сумма — или зачёркнутое до неразборчивости.
 * @param {CanvasRenderingContext2D} g
 * @param {Placed} placed
 * @param {string} font
 * @param {number} seed
 */
function entry(g, { row, box, lines, size }, font, seed) {
  const x = box.x + ROW_ROOM;
  const y = box.y + size * 0.85;
  g.save();
  g.fillStyle = g.strokeStyle = GRAPHITE;
  g.font = `${size}px "${font}"`;
  if (row.scrawl) scrawl(g, x, y, pageWidth() - LEDGER_PAGE.sum, size, seed);
  else {
    g.fillText(lines[0], x, y);
    if (row.right) {
      g.textAlign = 'right';
      g.fillText(row.right, x + pageWidth() - 10, y);
    }
  }
  g.restore();
}

/**
 * Неразборчивая строка: слова петлями, как пишет торопливая рука, и два волнистых штриха поверх.
 * @param {CanvasRenderingContext2D} g
 * @param {number} x
 * @param {number} y линия строки
 * @param {number} room
 * @param {number} size
 * @param {number} seed
 */
function scrawl(g, x, y, room, size, seed) {
  const next = random(seed * 13 + 1);
  let at = x;
  g.lineCap = g.lineJoin = 'round';
  g.lineWidth = size / 22;
  for (let w = 0; w < SCRAWL.words; w++) {
    const width = room * (0.1 + 0.12 * next());
    const loops = SCRAWL.loops * (0.6 + 0.8 * next());
    const tall = 0.18 + 0.12 * next();
    g.beginPath();
    for (let u = 0; u <= 1.0001; u += 0.01) {
      const turn = 2 * Math.PI * loops * u;
      const px = at + u * width - Math.sin(turn) * size * 0.08;
      const py = y - size * (0.12 + tall * (1 - Math.cos(turn)) / 2) - size * 0.25 * Math.max(0, Math.sin(u * 7 + w)) ** 8;
      if (u === 0) g.moveTo(px, py);
      else g.lineTo(px, py);
    }
    g.stroke();
    at += width + size * 0.35;
  }
  g.lineWidth = size / 13;
  for (let s = 0; s < SCRAWL.strokes; s++) {
    const [y0, y1] = [y - size * (0.15 + 0.2 * next()), y - size * (0.15 + 0.2 * next())];
    g.beginPath();
    for (let u = 0; u <= 1.0001; u += 0.02) g.lineTo(lerp(x - 12, at, u), lerp(y0, y1, u) + Math.sin(u * 9 + s * 2) * size * 0.04);
    g.stroke();
  }
}

/** @type {(view: DocumentView, measure: Measure) => Placed[]} */
function printed(view, measure) {
  let y = PRINT_PAGE.top;
  const size = Math.max(view.smallest, PRINT_PAGE.size);
  const step = size * PRINT_PAGE.leading;
  return view.rows.map((row) => {
    const text = [row.head, row.text].filter(Boolean).join('  ');
    const lines = wrap(text, PRINT_PAGE.width, (part) => measure(part, size));
    const box = { x: PRINT_PAGE.left - ROW_ROOM, y: y - size, width: PRINT_PAGE.width + 2 * ROW_ROOM, height: lines.length * step + ROW_ROOM };
    y += lines.length * step + PRINT_PAGE.gap;
    return { row, box, lines, size };
  });
}

/** Страница книги, лежащая на бумаге. @param {CanvasRenderingContext2D} g */
function sheetOf(g) {
  const { x, y, width, height } = PRINT_PAGE.page;
  g.save();
  g.shadowColor = PAGE_FACE.shadow;
  g.shadowBlur = PAGE_FACE.blur;
  g.fillStyle = PAGE_FACE.color;
  g.fillRect(x, y, width, height);
  g.restore();
}

/** Колонтитул печатной страницы. @type {(g: CanvasRenderingContext2D, text: string | null) => void} */
function heading(g, text) {
  if (!text) return;
  g.save();
  g.fillStyle = INK;
  g.font = `${PRINT_PAGE.heading}px "${PRINT}"`;
  g.letterSpacing = `${PRINT_PAGE.spacing}px`;
  g.textAlign = 'center';
  g.fillText(text, PRINT_PAGE.left + PRINT_PAGE.width / 2, PRINT_PAGE.top - 100);
  g.fillRect(PRINT_PAGE.left, PRINT_PAGE.top - 75, PRINT_PAGE.width, 2);
  g.restore();
}

/**
 * Статья словаря: заглавное слово жирным, дальше текст по строкам.
 * @param {CanvasRenderingContext2D} g
 * @param {Placed} placed
 * @param {string} font
 * @param {Measure} measure
 */
function article(g, { row, box, lines, size }, font, measure) {
  const x = box.x + ROW_ROOM;
  let y = box.y + size;
  g.save();
  g.fillStyle = INK;
  lines.forEach((line, i) => {
    g.font = `${size}px "${font}"`;
    if (i === 0 && row.head && line.startsWith(row.head)) {
      g.font = `bold ${size}px "${font}"`;
      g.fillText(row.head, x, y);
      g.font = `${size}px "${font}"`;
      g.fillText(line.slice(row.head.length), x + measure(row.head, size) * 1.04, y);
    } else g.fillText(line, x, y);
    y += size * PRINT_PAGE.leading;
  });
  g.restore();
}

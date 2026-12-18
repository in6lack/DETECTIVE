// Документ дела во весь кадр: книга-разворот в линейку, страница печатной книги или страница блокнота — в два столбца
// или сплошным списком.
// Строки по имени можно обвести, отметить, подчеркнуть, пока их читают, и взять крупно; в блокнот их ещё и дописывают.
import { aim, look } from '../camera.js';
import { column as stacked } from '../column.js';
import { GRAPHITE, H, HANDS, INK, RED, W, clamp, fit, lerp, makeCanvas, measurer, passed, random, smooth } from '../kit.js';
import { handwriting, inkTick, loadPaper, oldFilm, paper, pencilCircle, pencilLine } from '../paper.js';
import { wrap } from './card.js';

/** @import { DocumentRow, DocumentView, Draw, Event } from '../types.js' */
/** @import { Box } from '../camera.js' */
/** @import { Measure } from '../kit.js' */
/** @typedef {{ row: DocumentRow, box: Box, lines: string[], size: number }} Placed */
/** @typedef {(g: CanvasRenderingContext2D, placed: Placed, font: string, measure: Measure, k: number) => void} Written */

// Разворот: страницы, линейка, столбец сумм.
export const LEDGER_PAGE = { top: 170, bottom: 1000, left: 150, gutter: 70, step: 82, least: 66, size: 66, sum: 230, rule: 'rgba(70,70,80,0.28)' };
// Страница карманной книги посреди кадра: её края, столбец текста, кегль и межстрочье, колонтитул.
export const PRINT_PAGE = { page: { x: 470, y: 30, width: 980, height: 1020 }, top: 230, bottom: 1010, left: 540, width: 840, size: 46, leading: 1.36, gap: 30, heading: 34, spacing: 10 };
// Страница блокнота: её края, левый край каждого столбца, линия заголовков, шаг строк, кегль, разделитель, линейка.
export const NOTEBOOK = {
  page: { x: 430, y: 30, width: 1060, height: 1020 },
  left: [530, 1010],
  top: 250,
  bottom: 960,
  step: 140,
  least: 84,
  size: 84,
  room: 400,
  rule: 'rgba(70,90,130,0.22)',
};
// Список блокнота во всю ширину страницы: строка на каждой линейке, продолжение записи — с отступом.
export const LIST = { left: 490, width: 950, top: 130, bottom: 1010, step: 74, size: 46, indent: 46 };
const PAGE_FACE = { color: 'rgba(246,239,222,0.82)', shadow: 'rgba(40,28,15,0.4)', blur: 40 }; // светлее бумаги листа, зерно просвечивает
const SCRAWL = { words: 4, loops: 5, strokes: 2 }; // зачёркнутая строка: «слова» петлями и штрихи поверх
const ROW_ROOM = 16; // поля строки, когда её обводят или берут крупно
const UNDER = 0.2; // черта под строкой: на столько кеглей ниже её линии

/**
 * @param {DocumentView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  const font = HANDS[view.hand];
  const measure = measurer(font);
  const placed = view.paper === 'ledger' ? placeLedger(view, measure) : view.paper === 'print' ? printed(view, measure) : listed(view) ? placeList(view, measure) : placeColumns(view, measure);
  const written = listed(view) ? item : column;
  const named = new Map(placed.filter((p) => p.row.name !== null).map((p) => [/** @type {string} */ (p.row.name), p]));
  const boxes = new Map([...named].map(([name, p]) => [name, p.box]));
  const camera = view.close === null ? null : boxes.get(view.close) ?? null;
  if (view.close !== null && camera === null) throw new Error(`в документе нет строки ${view.close}`);
  /** @param {Placed} p */
  const pen = (p) => view.events.find((e) => e.kind === 'note' && e.value === p.row.name);
  const page = makeCanvas(W, H, (g) => {
    paper(g);
    if (view.paper === 'ledger') ruled(g);
    else if (view.paper === 'print') {
      sheetOf(g);
      heading(g, view.heading);
    } else notebook(g, listed(view));
    placed.forEach((p, i) => {
      if (view.paper === 'ledger') entry(g, p, font, i);
      else if (view.paper === 'print') article(g, p, font, measure);
      else if (!pen(p)) written(g, p, font, measure, 1);
    });
  });

  return (g, frame) => {
    g.save();
    look(g, aim(camera, frame, view.length));
    g.drawImage(page, 0, 0);
    for (const p of placed) {
      const event = view.paper === 'notebook' ? pen(p) : undefined;
      if (event) written(g, p, font, measure, passed(frame, event.start, event.end));
    }
    view.events.forEach((event, i) => {
      const box = boxes.get(String(event.value));
      if (!box) return;
      const k = passed(frame, event.start, event.end);
      if (event.kind === 'circle') pencilCircle(g, [box.x + box.width / 2, box.y + box.height / 2, box.width * 0.56, box.height * 0.7], smooth(k), 17 + i);
      if (event.kind === 'tick') inkTick(g, [box.x + box.width + ROW_ROOM, box.y + box.height / 2], k);
      if (event.kind === 'underline') {
        const { drawn, strength } = underlined(event, frame);
        const row = /** @type {Placed} */ (named.get(String(event.value)));
        if (strength > 0) underRows(row, view.paper, measure).forEach(([a, b], line) => pencilLine(g, a, b, drawn, 41 + i * 7 + line, fainter(RED, strength)));
      }
    });
    g.restore();
    oldFilm(g, frame, fps);
  };
}

/**
 * Черта под строкой: проводится за draw кадров от начала события, держится, пока строку читают, и за fade кадров после
 * end бледнеет до бумаги.
 * @param {Event} event
 * @param {number} frame
 * @returns {{ drawn: number, strength: number }}
 */
export function underlined(event, frame) {
  const drawn = smooth(clamp((frame - event.start) / Math.max(1, event.draw ?? 1)));
  const strength = 1 - clamp((frame - event.end) / Math.max(1, event.fade ?? 1));
  return { drawn, strength };
}

/**
 * Цвет #rrggbb, видный лишь на долю strength: бледнеющая черта карандаша.
 * @param {string} colour
 * @param {number} strength
 */
export function fainter(colour, strength) {
  return colour + Math.round(clamp(strength) * 255).toString(16).padStart(2, '0');
}

/**
 * Где проходит черта под каждой строкой записи: от её начала до конца текста, чуть ниже линии букв. Строки записи
 * стоят так, как их пишет своя бумага: печатная — через межстрочье, список блокнота — по линейке и с отступом.
 * @param {Placed} placed
 * @param {DocumentView['paper']} kind
 * @param {Measure} measure
 * @returns {[[number, number], [number, number]][]}
 */
export function underRows({ box, lines, size }, kind, measure) {
  const [base, step, indent] = kind === 'print' ? [size, size * PRINT_PAGE.leading, 0] : [size * 0.85, LIST.step, LIST.indent];
  return lines.map((line, i) => {
    const x = box.x + ROW_ROOM + (i ? indent : 0);
    const y = box.y + base + i * step + size * UNDER;
    return [[x - 6, y], [x + measure(line, size) + 6, y + 2]];
  });
}

/**
 * Строки разворота: первая половина — на левой странице, остальное — на правой.
 * @param {number} count
 * @returns {{ page: number, y: number }[]}
 */
export function ledgerRows(count) {
  const left = Math.ceil(count / 2);
  const ys = stacked(left, LEDGER_PAGE);
  return Array.from({ length: count }, (_, i) => {
    const page = Number(i >= left);
    return { page, y: ys[i - page * left] };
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

/**
 * Строки разворота на своих местах; строка с суммой тянется до суммы у правого края страницы.
 * @param {Pick<DocumentView, 'rows' | 'smallest'>} view
 * @param {Measure} measure
 * @returns {Placed[]}
 */
export function placeLedger(view, measure) {
  const room = pageWidth() - LEDGER_PAGE.sum;
  return ledgerRows(view.rows.length).map(({ page, y }, i) => {
    const row = view.rows[i];
    const text = row.text ?? '';
    const size = row.scrawl ? LEDGER_PAGE.size : fit(text, room, LEDGER_PAGE.size, view.smallest, measure);
    const width = row.scrawl ? room : row.right ? pageWidth() : measure(text, size);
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

/**
 * Строки блокнота по столбцам: заголовок наверху, остальное — ниже по порядку.
 * @param {Pick<DocumentView, 'rows' | 'smallest'>} view
 * @param {Measure} measure
 * @returns {Placed[]}
 */
export function placeColumns(view, measure) {
  const ys = [0, 1].map((c) => stacked(view.rows.filter((row) => row.column === c).length, NOTEBOOK));
  const seen = [0, 0];
  return view.rows.map((row) => {
    const c = row.column ?? 0;
    const at = seen[c]++;
    const text = row.head ?? row.text ?? '';
    const size = fit(text, NOTEBOOK.room, NOTEBOOK.size, view.smallest, measure);
    const [x, y] = [NOTEBOOK.left[c], ys[c][at]];
    const box = { x: x - ROW_ROOM, y: y - size * 0.85, width: measure(text, size) + 2 * ROW_ROOM, height: size * 1.25 };
    return { row, box, lines: [text], size };
  });
}

/** Страница блокнота без столбцов — сплошной список. @param {Pick<DocumentView, 'paper' | 'rows'>} view */
function listed(view) {
  return view.paper === 'notebook' && view.rows.every((row) => row.column === null);
}

/**
 * Записи списка друг под другом: каждая с новой линейки, длинная переносится.
 * @param {Pick<DocumentView, 'rows' | 'smallest'>} view
 * @param {Measure} measure
 * @returns {Placed[]}
 */
export function placeList(view, measure) {
  const size = Math.max(view.smallest, LIST.size);
  let y = LIST.top;
  const placed = view.rows.map((row) => {
    const lines = wrap(row.text ?? '', LIST.width - LIST.indent, (part) => measure(part, size));
    const width = Math.max(...lines.map((line, i) => measure(line, size) + (i ? LIST.indent : 0)));
    const box = { x: LIST.left - ROW_ROOM, y: y - size * 0.85, width: width + 2 * ROW_ROOM, height: (lines.length - 1) * LIST.step + size * 1.25 };
    y += lines.length * LIST.step;
    return { row, box, lines, size };
  });
  const { page } = NOTEBOOK;
  const off = placed.find(({ box }) => box.y < page.y || box.x + box.width > page.x + page.width);
  if (off) throw new Error(`запись «${off.row.text}» не помещается на странице блокнота`);
  const last = y - LIST.step;
  if (last > LIST.bottom) throw new Error(`список блокнота не помещается: последняя строка на ${last}, а низ — ${LIST.bottom}`);
  return placed;
}

/**
 * Запись списка рукой того, чей блокнот; k — сколько уже написано, строки пишутся одна за другой.
 * @type {Written}
 */
function item(g, { box, lines, size }, font, _, k) {
  let left = k * lines.join('').length;
  lines.forEach((line, i) => {
    handwriting(g, line, box.x + ROW_ROOM + (i ? LIST.indent : 0), box.y + size * 0.85 + i * LIST.step, size, clamp(left / line.length), font);
    left -= line.length;
  });
}

/**
 * Страница блокнота: линейка, а у столбцов — ещё и черта между ними.
 * @param {CanvasRenderingContext2D} g
 * @param {boolean} list
 */
function notebook(g, list) {
  sheetOf(g, NOTEBOOK.page);
  const { x, y, width, height } = NOTEBOOK.page;
  g.save();
  g.strokeStyle = NOTEBOOK.rule;
  g.lineWidth = 2;
  const step = list ? LIST.step : NOTEBOOK.step / 2;
  for (let line = list ? LIST.top + 12 : NOTEBOOK.top - step + 12; line < y + height - 20; line += step) {
    g.beginPath();
    g.moveTo(x + 20, line);
    g.lineTo(x + width - 20, line);
    g.stroke();
  }
  if (list) {
    g.restore();
    return;
  }
  g.strokeStyle = GRAPHITE;
  g.lineWidth = 3;
  g.beginPath();
  g.moveTo((NOTEBOOK.left[0] + NOTEBOOK.room + NOTEBOOK.left[1]) / 2 - 20, NOTEBOOK.top - NOTEBOOK.size * 1.3);
  g.lineTo((NOTEBOOK.left[0] + NOTEBOOK.room + NOTEBOOK.left[1]) / 2 - 20, NOTEBOOK.bottom);
  g.stroke();
  g.restore();
}

/**
 * Строка столбца рукой того, чей блокнот; заголовок подчёркнут. k — сколько уже написано.
 * @type {Written}
 */
function column(g, { row, box, lines, size }, font, measure, k) {
  const [x, y] = [box.x + ROW_ROOM, box.y + size * 0.85];
  handwriting(g, lines[0], x, y, size, k, font);
  if (!row.head || k < 1) return;
  g.save();
  g.strokeStyle = INK;
  g.lineWidth = size / 18;
  g.beginPath();
  g.moveTo(x - 6, y + size * 0.22);
  g.lineTo(x + measure(lines[0], size) + 10, y + size * 0.16);
  g.stroke();
  g.restore();
}

/** @type {(view: Pick<DocumentView, 'rows' | 'smallest'>, measure: Measure) => Placed[]} */
export function printed(view, measure) {
  let y = PRINT_PAGE.top;
  const size = Math.max(view.smallest, PRINT_PAGE.size);
  const step = size * PRINT_PAGE.leading;
  const placed = view.rows.map((row) => {
    const text = [row.head, row.text].filter(Boolean).join('  ');
    const lines = wrap(text, PRINT_PAGE.width, (part) => measure(part, size));
    const box = { x: PRINT_PAGE.left - ROW_ROOM, y: y - size, width: PRINT_PAGE.width + 2 * ROW_ROOM, height: lines.length * step + ROW_ROOM };
    y += lines.length * step + PRINT_PAGE.gap;
    return { row, box, lines, size };
  });
  const last = y - PRINT_PAGE.gap - step; // линия последней строки
  if (last > PRINT_PAGE.bottom) throw new Error(`текст печатной страницы не помещается: последняя строка на ${last.toFixed(0)}, а низ — ${PRINT_PAGE.bottom}`);
  return placed;
}

/**
 * Страница, лежащая на бумаге.
 * @param {CanvasRenderingContext2D} g
 * @param {{ x: number, y: number, width: number, height: number }} page
 */
function sheetOf(g, { x, y, width, height } = PRINT_PAGE.page) {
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
  g.font = `${PRINT_PAGE.heading}px "${HANDS.print}"`;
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

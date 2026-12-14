// Сводка улик загадки (docs/TZ/shorts.md, «Вид summary»): с события paper панель бледнеет до бумаги, а на земле
// проступает схема из самой сцены — полосы тона под цепочками следов (раньше прошли — светлее), пунктир версии
// подозреваемого со стрелкой и подписи машинкой в рамках: цепочек (чьи и когда), версии и короткие. Подпись стоит
// серединой в своей точке сцены, выноска тянется от рамки к точке улики. Всё проецируется в кадр на каждом кадре.
import { TYPED, clamp, passed, smooth } from '../kit.js';
import { tone } from '../colour.js';
import { wrap } from '../views/card.js';

/** @import { Event, Eye, Summary } from '../types.js' */

// Подпись: поля и интерлиньяж — доли кегля, рамка — точки; строки — по переводам строки текста и по ширине label_px
const LABEL = { pad: 0.4, lead: 1.15, stroke: 4 };
const DOT = 2; // точка на конце выноски: радиус к толщине линии
const ARROW = { long: 6, wide: 3.5 }; // стрелка версии: длина и полуширина к толщине линии
const NEAR = 1e-3; // точка ближе к камере, м, — за ней: её не проецируют
const CUT = 2 * NEAR; // путь, уходящий за камеру, обрезается чуть перед ней: конец ещё проецируется

/**
 * Насколько легла бумага на кадре: 0 до события, 1 с его конца, плавно между.
 * @param {number} frame
 * @param {Event} event
 */
export function paperShare(frame, event) {
  return smooth(passed(frame, event.start, event.end));
}

/**
 * Подписи сводки: строки не шире label_px кеглем text_px, рамка, точка сцены подписи и точка улики для выноски.
 * @param {Summary} summary
 * @param {(text: string, size: number) => number} measure
 */
export function layoutLabels(summary, measure) {
  const size = summary.text_px;
  const pad = size * LABEL.pad;
  /** @param {string} what @param {string} text @param {[number, number, number]} label @param {[number, number, number] | null} target */
  const one = (what, text, label, target) => {
    const rows = text.split('\n').flatMap((part) => wrap(part, summary.label_px - 2 * pad, (bit) => measure(bit, size)));
    const width = Math.max(...rows.map((row) => measure(row, size))) + 2 * pad;
    return { what, text, rows, size, width, height: rows.length * size * LABEL.lead + 2 * pad, label, target };
  };
  return [
    ...summary.trails.map((trail) => one(`подпись цепочки ${trail.id}`, trail.text, trail.label, trail.at)),
    ...(summary.claim ? [one(`подпись версии «${summary.claim.text}»`, summary.claim.text, summary.claim.label, null)] : []),
    ...summary.notes.map((note) => one(`подпись «${note.text}»`, note.text, note.label, note.at)),
  ];
}

/** @typedef {ReturnType<typeof layoutLabels>[number]} Label */

/**
 * Рамка подписи, что стоит серединой в точке at кадра, вместе со штрихом.
 * @param {Label} label
 * @param {[number, number]} at
 * @returns {[number, number, number, number]}
 */
export function labelBox(label, [x, y]) {
  const [w, h] = [label.width / 2 + LABEL.stroke / 2, label.height / 2 + LABEL.stroke / 2];
  return [x - w, y - h, x + w, y + h];
}

/**
 * Где подписи на кадре: рамки со штрихом; точка подписи за камерой — ошибка.
 * @param {Label[]} labels
 * @param {Eye} eye точка сцены — в точку кадра и расстояние
 * @param {(point: [number, number]) => [number, number]} place точка кадра сцены — в точку кадра плана
 */
export function labelBoxes(labels, eye, place) {
  return labels.map((label) => {
    const [x, y, far] = eye(label.label);
    if (far <= NEAR) throw new Error(`${label.what}: её точка за камерой`);
    return { what: label.what, box: labelBox(label, place([x, y])) };
  });
}

/**
 * Пересекаются ли прямоугольники.
 * @param {[number, number, number, number]} a
 * @param {[number, number, number, number]} b
 */
export function overlap(a, b) {
  return a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
}

/**
 * Части ломаной сцены перед камерой — ломаными кадра. Отрезок, уходящий за камеру, обрезается там, где уходит: глубина
 * вдоль отрезка в сцене меняется линейно; части по разные стороны выброшенного не соединяются.
 * @param {[number, number, number][]} points
 * @param {Eye} eye
 * @param {(point: [number, number]) => [number, number]} place
 * @returns {[number, number][][]}
 */
export function frontRuns(points, eye, place) {
  const depth = points.map((point) => eye(point)[2]);
  /** @param {[number, number, number]} point */
  const flat = (point) => {
    const [x, y] = eye(point);
    return place([x, y]);
  };
  /** @param {number} a перед камерой @param {number} b за ней */
  const edge = (a, b) => {
    const t = Math.max(0, (depth[a] - CUT) / (depth[a] - depth[b]));
    const [p, q] = [points[a], points[b]];
    return flat(/** @type {[number, number, number]} */ (p.map((v, i) => v + (q[i] - v) * t)));
  };
  /** @type {[number, number][][]} */
  const runs = [];
  /** @type {[number, number][]} */
  let run = [];
  points.forEach((point, i) => {
    const front = depth[i] > NEAR;
    if (i > 0 && front !== depth[i - 1] > NEAR) {
      if (front) run = [edge(i, i - 1)];
      else {
        run.push(edge(i - 1, i));
        runs.push(run);
        run = [];
      }
    }
    if (front) run.push(flat(point));
  });
  runs.push(run);
  return runs.filter((part) => part.length >= 2);
}

/**
 * Острие стрелки версии на кадре: треугольник у конца пути; null — конец пути за камерой.
 * @param {Summary} summary
 * @param {Eye} eye
 * @param {(point: [number, number]) => [number, number]} place
 * @returns {[number, number][] | null}
 */
export function arrowHead(summary, eye, place) {
  const path = summary.claim?.path;
  if (!path || eye(path[path.length - 1])[2] <= NEAR) return null;
  const last = frontRuns(path, eye, place).at(-1);
  if (!last) return null;
  const [a, b] = last.slice(-2);
  const angle = Math.atan2(b[1] - a[1], b[0] - a[0]);
  const [long, wide] = [ARROW.long * summary.line_px, ARROW.wide * summary.line_px];
  const [c, s] = [Math.cos(angle), Math.sin(angle)];
  return [
    [b[0] + c * long, b[1] + s * long],
    [b[0] - s * wide, b[1] + c * wide],
    [b[0] + s * wide, b[1] - c * wide],
  ];
}

/**
 * Выноска подписи: от рамки к точке улики; null — у подписи нет улики или точка за камерой.
 * @param {Label} label
 * @param {Eye} eye
 * @param {(point: [number, number]) => [number, number]} place
 * @returns {{ from: [number, number], to: [number, number] } | null}
 */
export function leader(label, eye, place) {
  if (!label.target) return null;
  const [tx, ty, far] = eye(label.target);
  const [lx, ly, lfar] = eye(label.label);
  if (far <= NEAR || lfar <= NEAR) return null;
  const to = place([tx, ty]);
  const box = labelBox(label, place([lx, ly]));
  return { from: [clamp(to[0], box[0], box[2]), clamp(to[1], box[1], box[3])], to };
}

/**
 * Знаки схемы, которые подпись не закрывает: острие стрелки версии и точки выносок на уликах — рамками на кадре.
 * @param {Summary} summary
 * @param {Label[]} labels
 * @param {Eye} eye
 * @param {(point: [number, number]) => [number, number]} place
 * @returns {{ what: string, box: [number, number, number, number] }[]}
 */
export function schemaMarks(summary, labels, eye, place) {
  /** @type {{ what: string, box: [number, number, number, number] }[]} */
  const marks = [];
  const head = arrowHead(summary, eye, place);
  if (head && summary.claim) {
    const [xs, ys] = [head.map((p) => p[0]), head.map((p) => p[1])];
    const box = /** @type {[number, number, number, number]} */ ([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]);
    marks.push({ what: `стрелку версии «${summary.claim.text}»`, box });
  }
  const dot = summary.line_px * DOT;
  for (const label of labels) {
    const line = leader(label, eye, place);
    if (!line) continue;
    const [x, y] = line.to;
    marks.push({ what: `точку выноски: ${label.what}`, box: [x - dot, y - dot, x + dot, y + dot] });
  }
  return marks;
}

/**
 * Схема под обводками: полосы цепочек, пунктир версии, выноски. k — насколько легла бумага.
 * @param {CanvasRenderingContext2D} g
 * @param {Summary} summary
 * @param {Label[]} labels
 * @param {Eye} eye
 * @param {(point: [number, number]) => [number, number]} place
 * @param {number} k
 * @param {[number, number, number, number]} area где рисунок: полосы и линии не выходят за панель комикса
 */
export function drawSchema(g, summary, labels, eye, place, k, area) {
  if (k <= 0) return;
  g.save();
  g.beginPath();
  g.rect(area[0], area[1], area[2] - area[0], area[3] - area[1]);
  g.clip();
  g.globalAlpha = k;
  g.lineCap = 'round';
  g.lineJoin = 'round';
  g.globalCompositeOperation = 'multiply'; // полоса тона — под следами: их контур виден сквозь неё
  g.lineWidth = summary.trail_px;
  for (const trail of summary.trails) {
    g.strokeStyle = tone(summary.ink, summary.paper, trail.tone);
    for (const run of frontRuns(trail.path, eye, place)) stroke(g, run);
  }
  g.globalCompositeOperation = 'source-over';
  g.strokeStyle = g.fillStyle = summary.ink;
  g.lineWidth = summary.line_px;
  if (summary.claim) {
    g.setLineDash(summary.dash_px);
    for (const run of frontRuns(summary.claim.path, eye, place)) stroke(g, run);
    g.setLineDash([]);
    const head = arrowHead(summary, eye, place);
    if (head) fill(g, head);
  }
  for (const label of labels) {
    const line = leader(label, eye, place);
    if (!line) continue;
    stroke(g, [line.from, line.to]);
    g.beginPath();
    g.arc(line.to[0], line.to[1], summary.line_px * DOT, 0, Math.PI * 2);
    g.fill();
  }
  g.restore();
}

/**
 * Подписи поверх обводок: рамка бумагой, строки машинкой. k — насколько легла бумага.
 * @param {CanvasRenderingContext2D} g
 * @param {Summary} summary
 * @param {Label[]} labels
 * @param {Eye} eye
 * @param {(point: [number, number]) => [number, number]} place
 * @param {number} k
 */
export function drawLabels(g, summary, labels, eye, place, k) {
  if (k <= 0) return;
  g.save();
  g.globalAlpha = k;
  for (const label of labels) {
    const [x, y, far] = eye(label.label);
    if (far <= NEAR) continue;
    const box = labelBox(label, place([x, y]));
    const inner = LABEL.stroke / 2;
    const [left, top] = [box[0] + inner, box[1] + inner];
    g.fillStyle = summary.paper;
    g.strokeStyle = summary.ink;
    g.lineWidth = LABEL.stroke;
    g.fillRect(left, top, label.width, label.height);
    g.strokeRect(left, top, label.width, label.height);
    g.fillStyle = summary.ink;
    g.font = `${label.size}px "${TYPED}"`;
    g.textAlign = 'left';
    g.textBaseline = 'top';
    const pad = label.size * LABEL.pad;
    label.rows.forEach((row, i) => g.fillText(row, left + pad, top + pad + i * label.size * LABEL.lead));
  }
  g.restore();
}

/**
 * Ломаная по точкам кадра.
 * @param {CanvasRenderingContext2D} g
 * @param {[number, number][]} points
 */
function stroke(g, points) {
  if (points.length < 2) return;
  g.beginPath();
  g.moveTo(...points[0]);
  for (const point of points.slice(1)) g.lineTo(...point);
  g.stroke();
}

/**
 * Залитый многоугольник по точкам кадра.
 * @param {CanvasRenderingContext2D} g
 * @param {[number, number][]} points
 */
function fill(g, points) {
  g.beginPath();
  g.moveTo(...points[0]);
  for (const point of points.slice(1)) g.lineTo(...point);
  g.closePath();
  g.fill();
}

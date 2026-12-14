// Сводка улик загадки (docs/TZ/shorts.md, «Вид summary»): с события paper макет бледнеет до бумаги, а на земле
// проступает схема из самой сцены — полосы тона под цепочками следов (раньше прошли — светлее), пунктир версии
// подозреваемого со стрелкой и подписи машинкой в рамках: цепочек (чьи и когда), версии и короткие. Подпись стоит
// серединой в своей точке сцены, выноска тянется от рамки к точке улики. Всё проецируется в кадр на каждом кадре.
import { TYPED, clamp, passed, smooth } from '../kit.js';
import { wrap } from '../views/card.js';

/** @import { Event, Eye, Summary } from '../types.js' */

// Подпись: поля и интерлиньяж — доли кегля, рамка — точки; строки — по переводам строки текста и по ширине label_px
const LABEL = { pad: 0.4, lead: 1.15, stroke: 4 };
const DOT = 2; // точка на конце выноски: радиус к толщине линии
const ARROW = { long: 6, wide: 3.5 }; // стрелка версии: длина и полуширина к толщине линии
const NEAR = 1e-3; // точка ближе к камере, м, — за ней: её не проецируют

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
  /** @param {[number, number, number][]} points */
  const seen = (points) =>
    points
      .map(eye)
      .filter((p) => p[2] > NEAR)
      .map((p) => place([p[0], p[1]]));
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
    stroke(g, seen(trail.path));
  }
  g.globalCompositeOperation = 'source-over';
  g.strokeStyle = g.fillStyle = summary.ink;
  g.lineWidth = summary.line_px;
  if (summary.claim) {
    const path = seen(summary.claim.path);
    g.setLineDash(summary.dash_px);
    stroke(g, path);
    g.setLineDash([]);
    if (path.length >= 2) arrow(g, path[path.length - 2], path[path.length - 1], summary.line_px);
  }
  for (const label of labels) {
    if (!label.target) continue;
    const [tx, ty, far] = eye(label.target);
    const [lx, ly, lfar] = eye(label.label);
    if (far <= NEAR || lfar <= NEAR) continue;
    const to = place([tx, ty]);
    const box = labelBox(label, place([lx, ly]));
    const from = /** @type {[number, number]} */ ([clamp(to[0], box[0], box[2]), clamp(to[1], box[1], box[3])]);
    stroke(g, [from, to]);
    g.beginPath();
    g.arc(to[0], to[1], summary.line_px * DOT, 0, Math.PI * 2);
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
 * Стрелка на конце версии: от a к b, остриём за b.
 * @param {CanvasRenderingContext2D} g
 * @param {[number, number]} a
 * @param {[number, number]} b
 * @param {number} width толщина линии
 */
function arrow(g, a, b, width) {
  const angle = Math.atan2(b[1] - a[1], b[0] - a[0]);
  const [long, wide] = [ARROW.long * width, ARROW.wide * width];
  const [c, s] = [Math.cos(angle), Math.sin(angle)];
  g.beginPath();
  g.moveTo(b[0] + c * long, b[1] + s * long);
  g.lineTo(b[0] - s * wide, b[1] + c * wide);
  g.lineTo(b[0] + s * wide, b[1] - c * wide);
  g.closePath();
  g.fill();
}

/**
 * Тон полосы: доля туши share между бумагой и тушью.
 * @param {string} ink
 * @param {string} paper
 * @param {number} share
 */
export function tone(ink, paper, share) {
  const [a, b] = [hex(ink), hex(paper)];
  const mixed = b.map((c, i) => Math.round(c + (a[i] - c) * share));
  return `rgb(${mixed.join(', ')})`;
}

/** @param {string} colour */
function hex(colour) {
  const n = Number.parseInt(colour.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}


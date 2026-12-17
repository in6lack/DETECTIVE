// Опись Киры: строки от руки и рядом улика — или одна улика во весь кадр, с карандашом и галочками.
import { column } from '../column.js';
import { loadDrawing } from '../drawing.js';
import { drawEvidence, loadEvidence, spotsOf } from '../evidence/evidence.js';
import { H, HAND, INK, W, easeOut, fit, lerp, makeCanvas, measurer, passed, smooth } from '../kit.js';
import { handwriting, inkTick, loadPaper, oldFilm, paper, pencilCircle } from '../paper.js';

/** @import { Draw, InventoryLine, InventoryView } from '../types.js' */
/** @typedef {HTMLImageElement | HTMLCanvasElement} Drawing */

// width — строка заходит под левый край улики: рисунок там уже растворился в бумаге.
const LIST = { x: 92, width: 900, top: 250, bottom: 960, step: 118, least: 54, size: 41 };
const ART = { x: 1405, y: 550, scale: 0.9, rx: 540, ry: 445 }; // улика рядом со строками: середина и края рисунка
const CLIP = { width: 1100, height: 760 }; // кусок иллюстрации рядом со строками
const FULL = { rx: 900, ry: 515, zoom: 0.07, seed: 12 };
const AGAIN = { rx: 0.12, ry: 0.15 }; // второй раз обводят с запасом

/**
 * @param {InventoryView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  await loadEvidence(view.full === null ? view.lines.flatMap((line) => line.evidence ?? []) : [view.full]);
  /** @type {Map<number, Drawing>} */
  const images = new Map();
  for (const line of view.lines) {
    if (line.image) images.set(line.number, await loadDrawing(line.image, line.faces));
  }
  const measure = measurer(HAND);
  const sizes = view.full === null ? view.lines.map((line) => fit(written(line), LIST.width, LIST.size, view.smallest, measure)) : [];
  return (g, frame) => {
    paper(g);
    if (view.full === null) page(g, view, images, sizes, frame);
    else whole(g, view, view.full, frame);
    oldFilm(g, frame, fps);
  };
}

/** Строка описи, как её пишут. @param {InventoryLine} line */
function written({ number, text }) {
  return `${number}.  ${text}`;
}

/** @type {(g: CanvasRenderingContext2D, view: InventoryView, images: Map<number, Drawing>, sizes: number[], frame: number) => void} */
function page(g, view, images, sizes, frame) {
  const rows = layout(view.lines.length);
  const pens = strokes(view);
  const at = current(pens, frame);
  if (at >= 0) beside(g, view, view.lines[at], images, pens[at].start, frame);
  view.lines.forEach((line, i) => {
    handwriting(g, written(line), LIST.x, rows[i], sizes[i], passed(frame, pens[i].start, pens[i].end));
  });
}

/** Где лежат строки. @param {number} count */
export function layout(count) {
  return column(count, LIST);
}

/**
 * Когда пишется каждая строка; те, что уже на листе, написаны до начала плана.
 * @param {Pick<InventoryView, 'lines' | 'written' | 'reveal' | 'events'>} view
 */
export function strokes(view) {
  return view.lines.map((line, i) => {
    if (i < view.written) return { start: -view.reveal, end: -view.reveal };
    const event = view.events.find((e) => e.kind === 'write' && e.value === line.number);
    if (!event) throw new Error(`строку ${line.number} не пишут`);
    return { start: event.start, end: event.end };
  });
}

/**
 * Номер последней начатой строки: её улика и видна; −1 — ещё ни одной.
 * @param {{ start: number }[]} pens
 * @param {number} frame
 */
export function current(pens, frame) {
  return pens.findLastIndex((pen) => pen.start <= frame);
}

/** @type {(g: CanvasRenderingContext2D, view: InventoryView, line: InventoryLine, images: Map<number, Drawing>, start: number, frame: number) => void} */
function beside(g, view, line, images, start, frame) {
  const reveal = easeOut(passed(frame, start, start + view.reveal));
  const image = images.get(line.number);
  g.save();
  if (line.evidence) {
    const turn = passed(frame, start, view.length);
    const drawn = drawEvidence(line.evidence, { reveal, turn, rx: ART.rx, ry: ART.ry, seed: line.number * 1.7 });
    const [width, height] = [W * ART.scale, H * ART.scale];
    g.globalCompositeOperation = 'multiply';
    g.drawImage(drawn, ART.x - width / 2, ART.y - height / 2, width, height);
  } else if (image && line.crop) {
    g.globalCompositeOperation = 'multiply';
    g.globalAlpha = reveal;
    g.drawImage(clipping(image, line.crop), ART.x - CLIP.width / 2, ART.y - CLIP.height / 2);
  } else if (line.missing) {
    g.globalAlpha = reveal;
    g.fillStyle = INK;
    g.font = `34px "${HAND}", "Segoe Print", cursive`;
    g.textAlign = 'center';
    g.fillText(`[${line.missing}]`, ART.x, ART.y, 2 * ART.rx);
  }
  g.restore();
}

/**
 * Кусок иллюстрации, края которого растворяются в бумаге.
 * @param {Drawing} image
 * @param {[number, number, number, number]} crop
 */
function clipping(image, [left, top, width, height]) {
  return makeCanvas(CLIP.width, CLIP.height, (g) => {
    const [sx, sy, sw, sh] = [left * image.width, top * image.height, width * image.width, height * image.height];
    const scale = Math.min(CLIP.width / sw, CLIP.height / sh);
    const [w, h] = [sw * scale, sh * scale];
    g.filter = 'grayscale(1) brightness(1.22) contrast(1.12)';
    g.drawImage(image, sx, sy, sw, sh, (CLIP.width - w) / 2, (CLIP.height - h) / 2, w, h);
    g.filter = 'none';
    g.globalCompositeOperation = 'destination-in';
    g.translate(CLIP.width / 2, CLIP.height / 2);
    g.scale(w / 2, h / 2);
    const fade = g.createRadialGradient(0, 0, 0.35, 0, 0, 1);
    fade.addColorStop(0, '#000');
    fade.addColorStop(0.7, '#000');
    fade.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = fade;
    g.fillRect(-2, -2, 4, 4);
  });
}

/** @type {(g: CanvasRenderingContext2D, view: InventoryView, name: string, frame: number) => void} */
function whole(g, view, name, frame) {
  const zoom = lerp(1, 1 + FULL.zoom, smooth(passed(frame, 0, view.length - 1)));
  const spots = spotsOf(name);
  g.save();
  g.translate(W / 2, H / 2);
  g.scale(zoom, zoom);
  g.translate(-W / 2, -H / 2);
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.drawImage(drawEvidence(name, { reveal: 1, turn: 1, rx: FULL.rx, ry: FULL.ry, seed: FULL.seed }), 0, 0, W, H);
  g.restore();
  /** @type {Map<unknown, number>} */
  const circled = new Map();
  view.events.forEach((event, i) => {
    const spot = spots[String(event.value)] ?? {};
    const k = passed(frame, event.start, event.end);
    if (event.kind === 'circle' && spot.circle) {
      const times = circled.get(event.value) ?? 0;
      circled.set(event.value, times + 1);
      const [x, y, rx, ry] = spot.circle;
      pencilCircle(g, [x, y, rx * (1 + AGAIN.rx * times), ry * (1 + AGAIN.ry * times)], smooth(k), FULL.seed + i);
    }
    if (event.kind === 'tick' && spot.tick) inkTick(g, spot.tick, k);
  });
  g.restore();
}

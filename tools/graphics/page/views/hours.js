// Хронология: кто и когда выходил, полосами по шкале времени. Полоса закрашена, пока человек на месте; в дыре —
// подпись, с какой минуты по какую. Пишет её та рука, чей это список.
import { aim, look } from '../camera.js';
import { GRAPHITE, H, HANDS, INK, W, clamp, fit, makeCanvas, measurer, passed, smooth } from '../kit.js';
import { loadPaper, oldFilm, paper, pencilCircle, pencilLine } from '../paper.js';

/** @import { Draw, HoursSpan, HoursView } from '../types.js' */
/** @import { Measure } from '../kit.js' */
/** @typedef {{ x: number, y: number, width: number, height: number }} Box */

const SHEET = { x: 110, y: 50, width: 1700, height: 980, color: 'rgba(246,239,222,0.82)', shadow: 'rgba(40,28,15,0.4)', blur: 40 };
const HEADING = { x: 190, y: 150, size: 64 };
export const AXIS = { left: 560, right: 1720, y: 270, size: 40, rule: 'rgba(59,55,50,0.28)' };
export const ROWS = { top: 400, bottom: 900, step: 125, x: 190, width: 330, size: 54, bar: 40, time: 38, below: 50 };
const ROOM = { x: 30, y: 26 }; // поля того, что обводят
const RING = { x: 0.56, y: 0.54 }; // полуоси красного овала в долях обведённого: углы срезает, страницу не покидает
const GAP_ROOM = { x: 18, y: 10 }; // поля дыры с её подписью, когда её обводят: овалы соседних полос не сходятся
const OVAL_SHARE = 0.6; // какую долю события рисуется каждый из нескольких овалов

/**
 * @param {HoursView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  const font = HANDS[view.hand];
  const measure = measurer(font);
  const ys = rowsAt(view.rows.length);
  const page = makeCanvas(W, H, (g) => {
    paper(g);
    sheet(g);
    if (view.heading) write(g, view.heading, HEADING.x, HEADING.y, fit(view.heading, SHEET.width - 2 * (HEADING.x - SHEET.x), HEADING.size, view.smallest, measure), font);
    scale(g, view, ys, measure, font);
    view.rows.forEach((row, i) => {
      write(g, row.title, ROWS.x, ys[i] + ROWS.size * 0.3, fit(row.title, ROWS.width, ROWS.size, view.smallest, measure), font);
      for (const [a, b] of present(row.out, view.minutes)) bar(g, timeX(a, view.minutes), timeX(b, view.minutes), ys[i], 7 * i + a);
      for (const out of row.out) {
        const size = fit(out.text, Infinity, ROWS.time, view.smallest, measure);
        const middle = timeX((out.from + out.to) / 2, view.minutes);
        write(g, out.text, middle - measure(out.text, size) / 2, ys[i] + ROWS.bar / 2 + ROWS.below, size, font);
      }
    });
  });
  const boxes = places(view, ys, measure);

  return (g, frame) => {
    g.save();
    look(g, aim(null, frame, view.length));
    g.drawImage(page, 0, 0);
    view.events.forEach((event, i) => {
      const circled = event.kind === 'circle' ? boxes.get(String(event.value)) ?? [] : [];
      const k = passed(frame, event.start, event.end);
      circled.forEach((box, j) => {
        const ring = /** @type {[number, number, number, number]} */ ([box.x + box.width / 2, box.y + box.height / 2, box.width * RING.x, box.height * RING.y]);
        pencilCircle(g, ring, smooth(stagger(k, j, circled.length)), 71 + 7 * i + j);
      });
    });
    g.restore();
    oldFilm(g, frame, fps);
  };
}

/**
 * Середины полос: сверху вниз, а когда их много — теснее.
 * @param {number} count
 */
export function rowsAt(count) {
  const step = count > 1 ? Math.min(ROWS.step, (ROWS.bottom - ROWS.top) / (count - 1)) : 0;
  return Array.from({ length: count }, (_, i) => ROWS.top + i * step);
}

/**
 * Где на шкале минута at.
 * @param {number} at минуты от начала шкалы
 * @param {number} length минут на шкале
 */
export function timeX(at, length) {
  return AXIS.left + ((AXIS.right - AXIS.left) * at) / length;
}

/**
 * Когда человек был на месте: вся шкала без его выходов.
 * @param {HoursSpan[]} out
 * @param {number} length
 * @returns {[number, number][]}
 */
export function present(out, length) {
  const edges = [0, ...out.flatMap((span) => [span.from, span.to]), length];
  /** @type {[number, number][]} */
  const spans = [];
  for (let i = 0; i < edges.length; i += 2) if (edges[i + 1] > edges[i]) spans.push([edges[i], edges[i + 1]]);
  return spans;
}

/**
 * Что можно обвести: полосу целиком и окно — дыру каждой полосы в окне, с подписью её минут. У каждого своя дыра в
 * своё время, общей дыры нет, поэтому окно обводится не одним овалом, а овалом на каждую дыру.
 * @param {HoursView} view
 * @param {number[]} ys
 * @param {Measure} measure
 */
function places(view, ys, measure) {
  /** @type {Map<string, Box[]>} */
  const boxes = new Map();
  const below = ROWS.bar / 2 + ROWS.below;
  view.rows.forEach((row, i) => {
    const left = ROWS.x - ROOM.x;
    const top = ys[i] - ROWS.size / 2 - ROOM.y;
    boxes.set(row.name, [{ x: left, y: top, width: AXIS.right + ROOM.x - left, height: ys[i] + below + ROOM.y - top }]);
  });
  const window = view.window;
  if (window) {
    const gaps = view.rows.flatMap((row, i) =>
      inWindow(row.out, window).map((out) => {
        const half = measure(out.text, ROWS.time) / 2;
        const middle = timeX((out.from + out.to) / 2, view.minutes);
        const left = Math.min(timeX(out.from, view.minutes), middle - half) - GAP_ROOM.x;
        const right = Math.max(timeX(out.to, view.minutes), middle + half) + GAP_ROOM.x;
        const top = ys[i] - ROWS.bar / 2 - GAP_ROOM.y;
        return { x: left, y: top, width: right - left, height: ys[i] + below + GAP_ROOM.y - top };
      }),
    );
    boxes.set('window', gaps);
  }
  return boxes;
}

/**
 * Выходы, которые хоть отчасти попадают в окно.
 * @param {HoursSpan[]} out
 * @param {HoursSpan} window
 */
export function inWindow(out, window) {
  return out.filter((span) => span.from < window.to && span.to > window.from);
}

/**
 * Сколько обведено j-го из count овалов, когда всё событие пройдено на k: овалы идут друг за другом внахлёст и
 * кончаются вместе с событием.
 * @param {number} k
 * @param {number} j
 * @param {number} count
 */
export function stagger(k, j, count) {
  if (count <= 1) return k;
  const offset = (j * (1 - OVAL_SHARE)) / (count - 1);
  return clamp((k - offset) / OVAL_SHARE);
}

/**
 * Шкала: отметки времени сверху и тонкие линии вниз через все полосы.
 * @param {CanvasRenderingContext2D} g
 * @param {HoursView} view
 * @param {number[]} ys
 * @param {Measure} measure
 * @param {string} font
 */
function scale(g, view, ys, measure, font) {
  const bottom = (ys.at(-1) ?? ROWS.top) + ROWS.bar / 2 + ROWS.below;
  g.save();
  g.strokeStyle = AXIS.rule;
  g.lineWidth = 2;
  g.setLineDash([6, 10]);
  for (const tick of view.ticks) {
    const x = timeX(tick.at, view.minutes);
    const size = fit(tick.text, Infinity, AXIS.size, view.smallest, measure);
    write(g, tick.text, x - measure(tick.text, size) / 2, AXIS.y, size, font);
    g.beginPath();
    g.moveTo(x, AXIS.y + AXIS.size * 0.6);
    g.lineTo(x, bottom);
    g.stroke();
  }
  g.restore();
}

/**
 * Полоса «на месте»: графит, заштрихованный в два нажима, и контур карандашом.
 * @param {CanvasRenderingContext2D} g
 * @param {number} left
 * @param {number} right
 * @param {number} y середина полосы
 * @param {number} seed
 */
function bar(g, left, right, y, seed) {
  const [top, bottom] = [y - ROWS.bar / 2, y + ROWS.bar / 2];
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.fillStyle = GRAPHITE;
  g.globalAlpha = 0.42;
  g.fillRect(left, top, right - left, ROWS.bar);
  g.restore();
  /** @type {[number, number][]} */
  const corners = [[left, top], [right, top], [right, bottom], [left, bottom], [left, top]];
  corners.slice(1).forEach((to, i) => pencilLine(g, corners[i], to, 1, seed + i, GRAPHITE));
}

/** @type {(g: CanvasRenderingContext2D) => void} */
function sheet(g) {
  g.save();
  g.fillStyle = SHEET.color;
  g.shadowColor = SHEET.shadow;
  g.shadowBlur = SHEET.blur;
  g.fillRect(SHEET.x, SHEET.y, SHEET.width, SHEET.height);
  g.restore();
}

/**
 * Надпись рукой списка; y — линия строки.
 * @param {CanvasRenderingContext2D} g
 * @param {string} text
 * @param {number} x
 * @param {number} y
 * @param {number} size
 * @param {string} font
 */
function write(g, text, x, y, size, font) {
  g.save();
  g.font = `${size}px "${font}"`;
  g.fillStyle = INK;
  g.fillText(text, x, y);
  g.restore();
}

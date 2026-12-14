// Красный карандаш загадки (docs/TZ/shorts.md, «Обводка»): овал вокруг цели в кадре — тем же карандашом, что в описи
// серии, — и проверки до отрисовки: овал со штрихом в кадре и вне зон Shorts, цель не закрыта другими предметами.
import { easeOut, passed } from '../kit.js';
import { pencilCircle } from '../paper.js';

/** @import { CircleLook, Event, Eye, Whom, Zones } from '../types.js' */

// Насколько штрих pencilCircle (paper.js) выходит за полуоси: набухание второго прохода — до 1 + 0.025 + 0.03, дрожь —
// до 2 точек, полтолщины линии — до 3.75. Что охват верен, тест проверяет по самому рисунку.
export const STROKE = { swell: 1.055, out: 5.75 };

/** @typedef {[number, number, number, number]} Rect слева, сверху, справа, снизу — точки кадра */

/**
 * Овал вокруг точек кадра: середина охвата, полуоси — pad половины охвата, но не меньше min_px.
 * @param {[number, number][]} points
 * @param {Pick<CircleLook, 'pad' | 'min_px'>} look
 * @returns {[number, number, number, number]} середина и полуоси
 */
export function oval(points, look) {
  if (points.length === 0) throw new Error('у цели обводки нет точек');
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const [left, right, top, bottom] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const half = (/** @type {number} */ size) => Math.max((size / 2) * look.pad, look.min_px);
  return [(left + right) / 2, (top + bottom) / 2, half(right - left), half(bottom - top)];
}

/**
 * Куда доходит штрих овала.
 * @param {[number, number, number, number]} ring середина и полуоси
 * @returns {Rect}
 */
export function reach([x, y, rx, ry]) {
  const [ax, ay] = [rx * STROKE.swell + STROKE.out, ry * STROKE.swell + STROKE.out];
  return [x - ax, y - ay, x + ax, y + ay];
}

/**
 * Ложится ли прямоугольник на овал вместе со штрихом или на то, что он обводит.
 * @param {Rect} box
 * @param {[number, number, number, number]} ring середина и полуоси
 */
export function onOval(box, [x, y, rx, ry]) {
  const [ax, ay] = [rx * STROKE.swell + STROKE.out, ry * STROKE.swell + STROKE.out];
  const [nx, ny] = [Math.min(Math.max(x, box[0]), box[2]), Math.min(Math.max(y, box[1]), box[3])];
  return ((nx - x) / ax) ** 2 + ((ny - y) / ay) ** 2 < 1;
}

/**
 * Где на кадре ничего не закрывает интерфейс Shorts.
 * @param {Zones} zones
 * @param {number} width
 * @param {number} height
 * @returns {Rect}
 */
export function safe(zones, width, height) {
  return [zones.left * width, zones.top * height, (1 - zones.right) * width, (1 - zones.bottom) * height];
}

/**
 * Где прямоугольник box выходит за кадр или в зону Shorts; null — лежит, где можно.
 * @param {Rect} box
 * @param {Rect} room безопасная часть кадра
 * @param {number} width
 * @param {number} height
 */
export function outside(box, room, width, height) {
  const sides = /** @type {const} */ (['слева', 'сверху', 'справа', 'снизу']);
  const frame = [0, 0, width, height];
  const over = (/** @type {number[]} */ limit) =>
    sides.filter((_, i) => (i < 2 ? box[i] < limit[i] : box[i] > limit[i]));
  const cut = over(frame);
  if (cut.length) return `за кадром ${cut.join(' и ')}`;
  const hidden = over(room);
  return hidden.length ? `в зоне Shorts ${hidden.join(' и ')}` : null;
}

/**
 * Первое, что на кадрах from…to−1 выходит за кадр или в зону Shorts: надпись или овал вместе с кадром и стороной;
 * null — все кадры чисты. Проверяется каждый кадр: при ходе камеры за край уходит и поздний.
 * @param {number} from
 * @param {number} to
 * @param {(frame: number) => { what: string, box: Rect }[]} at что видно на кадре и где
 * @param {Rect} room безопасная часть кадра
 * @param {[number, number]} size кадр
 * @param {number} fps
 */
export function stray(from, to, at, room, [width, height], fps) {
  for (let frame = from; frame < to; frame++)
    for (const { what, box } of at(frame)) {
      const off = outside(box, room, width, height);
      if (off) return `${what}, кадр ${frame} (${(frame / fps).toFixed(2)} с от начала плана): ${off}`;
    }
  return null;
}

/**
 * Какая доля точек цели закрыта: точка вне кадра, за камерой или под чужой поверхностью, которая ближе неё больше
 * чем на depth_m. Поверхности самой цели (own) её не закрывают.
 * @param {[number, number, number][]} points
 * @param {Set<number>} own номера предметов цели
 * @param {Eye} eye
 * @param {Whom} whom
 * @param {number} depth
 */
export function hiddenShare(points, own, eye, whom, depth) {
  let hidden = 0;
  for (const point of points) {
    const [x, y, far] = eye(point);
    const seen = far > 0 ? whom(x, y) : null;
    if (seen === null || (seen.thing !== 0 && !own.has(seen.thing) && seen.far < far - depth)) hidden++;
  }
  return hidden / points.length;
}

/**
 * Сколько овала обведено на кадре frame: до события — ничего, на его первом кадре карандаш уже провёл штрих — это
 * первый красный кадр, — к концу события овал готов. Карандаш ложится сразу и замедляется к концу: с плавным разгоном
 * первый кадр вышел бы без красного.
 * @param {number} frame
 * @param {Pick<Event, 'start' | 'end'>} event
 */
export function drawn(frame, event) {
  return frame < event.start ? 0 : easeOut(passed(frame + 1, event.start, event.end));
}

/**
 * Обвести овал карандашом; k — сколько уже обведено.
 * @param {CanvasRenderingContext2D} g
 * @param {[number, number, number, number]} ring
 * @param {number} k
 * @param {number} seed
 */
export function drawCircle(g, ring, k, seed) {
  pencilCircle(g, ring, k, seed);
}

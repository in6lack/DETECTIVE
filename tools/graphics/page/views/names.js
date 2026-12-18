// Имена точек на плане дома: где лечь подписи, чтобы не задеть ни стен, ни надписей, ни вещей, ни других людей.
// Подпись пробует места вокруг точки — справа, слева, сверху, снизу и по углам, сначала вплотную, потом дальше, с
// выноской. Если чистого места нет (коридор уже подписи), берётся то, где под подписью меньше всего стены, и стена под
// подписью стирается. Идущая точка держит своё место, пока оно чистое; сменив его, подпись перетекает за NAME.move_s:
// на старом месте гаснет, на новом проступает, — не проезжая сквозь точку и стены. Место выбирается по пути точки на
// всё время перетекания вперёд, поэтому подпись уходит с места заранее и гаснет, ничего не задев. Яркость каждого
// места меняется плавно, сколько бы раз точка ни сменила место; гаснущее место, которое всё же стало хуже нынешнего
// (точка быстра, чистого места на всё окно нет), снимается сразу. Точка, которой имя не нужно (quiet — она в комнате,
// подписанной её же именем), гасит его и проступает им снова, когда выйдет. Кадры считаются по порядку от начала плана,
// поэтому кадр не зависит от того, что рисовали до него.
import { clamp, smooth } from '../kit.js';

/** @import { Point } from '../types.js' */
/** @typedef {[number, number, number, number]} Box левый, верхний, правый, нижний край — в точках кадра */
/** @typedef {[Point, Point]} Segment */
/** @typedef {{ walls: Segment[], boxes: Box[], bounds: Box }} Obstacles */
/** @typedef {{ box: Box, leader: Segment | null, alpha: number }} Name подпись в кадре; пока она перетекает, их несколько, alpha < 1 */
/** @typedef {{ name: string, at: Point | null, width: number, quiet?: boolean }} Mover где точка в этом кадре (null — её нет), ширина имени; quiet — имя не нужно */
/** @typedef {Map<number, number>} Shown видимые места подписи (номер в spots) и их яркость от 0 до 1, без сглаживания */

// Подпись — строка кегля size рядом с точкой радиуса r. Места: вплотную и ещё rings−1 кругов дальше на size; pad —
// зазор до стен и надписей и поля стёртой бумаги вокруг букв; move_s — сколько подпись перетекает на новое место.
export const NAME = { rings: 3, pad: 6, move_s: 0.35 };
// Порядок сторон: справа, слева, сверху, снизу, по углам.
const SIDES = /** @type {const} */ ([[1, 0], [-1, 0], [0, -1], [0, 1], [1, -1], [1, 1], [-1, -1], [-1, 1]]);

/**
 * Места для подписи вокруг точки, в порядке предпочтения: ближние круги раньше дальних, стороны — по SIDES.
 * @param {Point} at середина точки
 * @param {number} width ширина имени
 * @param {{ r: number, size: number, gap: number }} dot
 * @returns {Box[]}
 */
export function spots([x, y], width, { r, size, gap }) {
  /** @type {Box[]} */
  const out = [];
  for (let ring = 0; ring < NAME.rings; ring++) {
    const away = gap + ring * size;
    for (const [sx, sy] of SIDES) {
      const left = sx > 0 ? x + r + away : sx < 0 ? x - r - away - width : x - width / 2;
      const middle = sy > 0 ? y + r + away + size / 2 : sy < 0 ? y - r - away - size / 2 : y;
      out.push([left, middle - size / 2, left + width, middle + size / 2]);
    }
  }
  return out;
}

/**
 * Выноска от края точки к ближнему краю подписи; null — подпись лежит вплотную.
 * @param {Point} at
 * @param {Box} box
 * @param {{ r: number, gap: number }} dot
 * @returns {Segment | null}
 */
export function leaderOf([x, y], box, { r, gap }) {
  const to = /** @type {Point} */ ([clamp(x, box[0], box[2]), clamp(y, box[1], box[3])]);
  const length = Math.hypot(to[0] - x, to[1] - y);
  if (length <= r + gap * 1.5) return null;
  return [[x + ((to[0] - x) * r) / length, y + ((to[1] - y) * r) / length], to];
}

/**
 * Чем плохо место: перекрытая площадь надписей, вещей и других людей с зазором pad (и выход за границы; выноска через
 * них добавляет длину, что под ними прошла) — и сколько стены легло под подпись, в точках кадра; выноска через стену
 * стоит как стена длиной в подпись.
 * @param {Box} box
 * @param {Segment | null} leader
 * @param {Obstacles} near
 * @returns {{ covered: number, walls: number }}
 */
export function cost(box, leader, near) {
  const [l, t, r, b] = near.bounds;
  let covered = Math.max(0, l - box[0]) + Math.max(0, box[2] - r) + Math.max(0, t - box[1]) + Math.max(0, box[3] - b);
  const clear = grow(box, NAME.pad);
  for (const other of near.boxes) {
    covered += area(clear, other);
    if (leader) covered += inside(leader, grow(other, NAME.pad));
  }
  const touch = grow(box, NAME.pad);
  let walls = 0;
  for (const wall of near.walls) {
    walls += inside(wall, touch);
    if (leader && meets(wall, leader)) walls += box[2] - box[0];
  }
  return { covered, walls };
}

/**
 * Лучшее место для подписи: чистое — первое по порядку; иначе то, что задевает меньше. Прежнее место держится, пока
 * оно не хуже лучшего и не дальше его от точки: так идущая точка не перебрасывает имя со стороны на сторону, а
 * освободилось ближнее место — имя возвращается вплотную, без лишней выноски. ahead — где точка будет в следующие кадры и
 * что вокруг неё тогда: места сравниваются кадр за кадром, так что из чистых сейчас берётся то, что дольше останется
 * чистым, и подпись уходит с места заранее.
 * @param {Point} at
 * @param {number} width
 * @param {{ r: number, size: number, gap: number }} dot
 * @param {Obstacles} near
 * @param {number | null} held прежнее место — номер в spots
 * @param {{ at: Point, near: Obstacles }[]} [ahead]
 * @returns {number}
 */
export function choose(at, width, dot, near, held, ahead = []) {
  /** @type {number[][][]} по местам — задетое в каждом кадре */
  const score = spots(at, width, dot).map(() => []);
  for (const sample of [{ at, near }, ...ahead]) {
    spots(sample.at, width, dot).forEach((box, i) => {
      const { covered, walls } = cost(box, leaderOf(sample.at, box, dot), sample.near);
      score[i].push([covered, walls]);
    });
  }
  /** @type {(a: number[][], b: number[][]) => boolean} хуже в первом же кадре, где они различаются */
  const behind = (a, b) => {
    const k = a.findIndex((now, i) => worse(now, b[i]) || worse(b[i], now));
    return k >= 0 && worse(a[k], b[k]);
  };
  let best = 0;
  for (let i = 1; i < score.length; i++) if (behind(score[best], score[i])) best = i;
  const ring = (/** @type {number} */ place) => Math.floor(place / SIDES.length);
  return held !== null && !behind(score[held], score[best]) && ring(held) <= ring(best) ? held : best;
}

/**
 * Имена всех точек плана по кадрам. Каждый кадр выводится из всех прежних с начала плана, но считается один раз.
 * @param {(frame: number) => Mover[]} movers где точки в кадре — в порядке, в каком ставятся их имена
 * @param {{ r: number, size: number, gap: number }} dot
 * @param {Obstacles} fixed неподвижное: стены, надписи, вещи, границы
 * @param {number} fps
 * @returns {(frame: number) => Map<string, Name[]>}
 */
export function namer(movers, dot, fixed, fps) {
  const fade = Math.max(1, Math.round(NAME.move_s * fps));
  /** @type {Map<string, Name[]>[]} */
  const frames = [];
  /** @type {Map<string, { held: number | null, shown: Shown }>} */
  const state = new Map();
  /** @type {Mover[][]} */
  const where = [];
  /** @param {number} frame */
  const moving = (frame) => (where[frame] ??= movers(frame));
  /** @param {Point} at @returns {Box} */
  const spot = ([x, y]) => [x - dot.r, y - dot.r, x + dot.r, y + dot.r];
  /** @param {number} frame */
  const step = (frame) => {
    const here = moving(frame);
    /** @type {Map<string, Name[]>} */
    const out = new Map();
    /** @type {Box[]} имена, уже поставленные в этом кадре, с гаснущими */
    const placed = [];
    /** @type {(then: number, name: string) => Box[]} другие точки в кадре then */
    const othersAt = (then, name) => moving(then).flatMap((m) => (m.name !== name && m.at ? [spot(m.at)] : []));
    for (const { name, at, width, quiet } of here) {
      if (!at) {
        state.delete(name);
        continue;
      }
      const before = state.get(name);
      const boxes = spots(at, width, dot);
      const near = { ...fixed, boxes: [...fixed.boxes, ...othersAt(frame, name), ...placed] };
      /** @type {(place: number) => number[]} */
      const score = (place) => {
        const { covered, walls } = cost(boxes[place], leaderOf(at, boxes[place], dot), near);
        return [covered, walls];
      };
      // Впереди: где будет точка, пока длится перетекание, и другие точки тогда же; имена других — нынешние.
      const ahead = Array.from({ length: fade }, (_, k) => frame + k + 1).flatMap((then) => {
        const self = moving(then).find((m) => m.name === name)?.at;
        return self ? [{ at: self, near: { ...fixed, boxes: [...fixed.boxes, ...othersAt(then, name), ...placed] } }] : [];
      });
      const held = quiet ? null : choose(at, width, dot, near, before?.held ?? null, ahead);
      const spoilt = (/** @type {number} */ place) => worse(score(place), held === null ? [0, 0] : score(held));
      const shown = fading(before?.shown ?? new Map(), held, fade, spoilt, !before);
      state.set(name, { held, shown });
      out.set(name, [...shown].map(([place, level]) => ({ box: boxes[place], leader: leaderOf(at, boxes[place], dot), alpha: smooth(level) })));
      for (const place of shown.keys()) placed.push(boxes[place]);
    }
    frames[frame] = out;
  };
  return (frame) => {
    const at = Math.max(0, Math.floor(frame));
    for (let f = frames.length; f <= at; f++) step(f);
    return frames[at];
  };
}

/**
 * Яркость мест подписи в следующем кадре: нынешнее место held проступает, прочие гаснут, каждое на 1/fade за кадр;
 * held null — имя не нужно, гаснут все. Гаснущее место, которое хуже нынешнего, снимается сразу. Только что
 * появившаяся точка (fresh) встаёт с именем целиком. Нынешнее — последним: его рисуют поверх.
 * @param {Shown} before
 * @param {number | null} held
 * @param {number} fade
 * @param {(place: number) => boolean} spoilt
 * @param {boolean} fresh
 * @returns {Shown}
 */
export function fading(before, held, fade, spoilt, fresh) {
  /** @type {Shown} */
  const next = new Map();
  for (const [place, level] of before) {
    if (place !== held && !spoilt(place) && level - 1 / fade > 1e-9) next.set(place, level - 1 / fade);
  }
  if (held !== null) next.set(held, fresh ? 1 : Math.min(1, (before.get(held) ?? 0) + 1 / fade));
  return next;
}

/** Хуже ли a, чем b: сначала перекрытое, потом стены. @param {number[]} a @param {number[]} b */
function worse([ac, aw], [bc, bw]) {
  return ac > bc + 1e-6 || (Math.abs(ac - bc) <= 1e-6 && aw > bw + 1e-6);
}

/** @param {Box} a @param {Box} b */
function area(a, b) {
  return Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
}

/** @param {Box} box @param {number} by @returns {Box} */
export function grow([l, t, r, b], by) {
  return [l - by, t - by, r + by, b + by];
}

/**
 * Какая длина отрезка лежит в прямоугольнике: отсечение по краям (Лян — Барски); 0 — не задевает.
 * @param {Segment} segment
 * @param {Box} box
 */
export function inside([[ax, ay], [bx, by]], [l, t, r, b]) {
  const [dx, dy] = [bx - ax, by - ay];
  let [lo, hi] = [0, 1];
  for (const [p, q] of [[-dx, ax - l], [dx, r - ax], [-dy, ay - t], [dy, b - ay]]) {
    if (p === 0) {
      if (q < 0) return 0;
      continue;
    }
    const k = q / p;
    if (p < 0) lo = Math.max(lo, k);
    else hi = Math.min(hi, k);
    if (lo > hi) return 0;
  }
  return (hi - lo) * Math.hypot(dx, dy);
}

/**
 * Пересекаются ли два отрезка.
 * @param {Segment} a
 * @param {Segment} b
 */
function meets([[ax, ay], [bx, by]], [[cx, cy], [dx, dy]]) {
  const side = (/** @type {number} */ px, /** @type {number} */ py, /** @type {number} */ qx, /** @type {number} */ qy, /** @type {number} */ rx, /** @type {number} */ ry) =>
    Math.sign((qx - px) * (ry - py) - (qy - py) * (rx - px));
  return side(ax, ay, bx, by, cx, cy) * side(ax, ay, bx, by, dx, dy) < 0 && side(cx, cy, dx, dy, ax, ay) * side(cx, cy, dx, dy, bx, by) < 0;
}

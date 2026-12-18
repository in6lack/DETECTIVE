// План дома сверху: этажи рядом, стены карандашом, точки людей идут по своим путям, справа ложатся карточки.
// Всё на плане — в футах; вид сам вписывает этажи в своё место кадра, одинаково на всех планах дела.
import { aim, look } from '../camera.js';
import { cardFace, laid, signed } from '../cards.js';
import { GRAPHITE, H, HAND, INK, W, clamp, fit, lerp, makeCanvas, measurer, passed, smooth } from '../kit.js';
import limits from '../limits.json' with { type: 'json' };
import { handwriting, loadPaper, oldFilm, paper, pencilCircle, pencilLine } from '../paper.js';
import { NAME, grow, namer } from './names.js';

/** @import { Dot, Draw, HouseThing, HouseView, Point, Rect, Spot } from '../types.js' */
/** @import { Box, Name, Obstacles } from './names.js' */
/** @import { Measure } from '../kit.js' */
/** @typedef {[Point, Point]} Segment */
/** @typedef {{ scale: number, origins: Map<string, Point>, titles: Map<string, Point> }} Layout */
/** @typedef {{ floor: string, at: Point, alpha: number }} Whereabouts */

export const AREA = { x: 50, y: 24, width: 1200, height: 1032 }; // где лежат этажи слева от карточек
export const WIDE = { ...AREA, width: W - 2 * AREA.x }; // и без карточек: вся ширина кадра
const TITLE = { size: 48, room: 80 }; // подпись этажа над ним
const GAP = 90; // между этажами, в точках кадра
const PAD = 1.5; // поля вокруг нарисованного, в футах
// Карточки справа: середина первой и шаг; больше roomy — рядов четыре, и они теснее.
export const GRID = { x: 1440, y: 278, dx: 300, dy: 265, columns: 2, roomy: 6, tight: { y: 150, dy: 247 }, most: limits.grid };
const LABEL = 40; // подписи комнат
export const DOT = { r: 13, size: 38, gap: 12 };
// Ваза сверху: горло и цветы вокруг него, в футах; знак крупнее настоящей вазы, иначе на плане её не разглядеть.
export const VASE = { r: 0.42, petals: 6, petal: 0.36, reach: 0.62 };
const NAIL = { head: 0.32, shank: 0.95 }; // гвоздь: шляпка и торчащий стержень
/** Сколько места вещь занимает вокруг своей середины, в футах: по нему её обводят. */
const REACH = { vase: VASE.reach + VASE.petal, nail: NAIL.shank };
const STAIRS_FT = 4; // переход на другой этаж по времени — как столько футов пути
const APPEAR_FT = 1.5; // на этом отрезке пути входящая точка проступает
// Красный овал вокруг точки с подписью — в долях её размера; alone — вокруг точки без имени, в радиусах точки.
const RING = { x: 1.5, y: 1.15, alone: 2.5 };
const LEADER = 2; // выноска от точки к отнесённому имени, толщина

/**
 * @param {HouseView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  if (view.cards.length && view.slots > GRID.most) throw new Error(`рядом с планом помещается ${GRID.most} карточек, а их ${view.slots}`);
  const measure = measurer(HAND);
  /** @type {[string, number][]} */
  const texts = [
    ...view.floors.map((floor) => /** @type {[string, number]} */ ([floor.title, TITLE.size])),
    ...view.labels.map((label) => /** @type {[string, number]} */ ([label.text, LABEL])),
    ...view.dots.map((dot) => /** @type {[string, number]} */ ([dot.label, DOT.size])),
  ];
  for (const [text, size] of texts) fit(text, Infinity, size, view.smallest, measure); // не мельче порога
  const plan = layout(view);
  const { page, signs } = drawing(view, plan, measure);
  /** @type {Map<string, HTMLCanvasElement>} */
  const faces = new Map();
  for (const card of view.cards) faces.set(card.name, await cardFace(card, measure, view.smallest));
  const widths = new Map(view.dots.map((dot) => [dot.name, measure(dot.label, DOT.size)]));
  const names = namer(
    (frame) =>
      view.dots.map((dot) => {
        const where = whereabouts(dot, view, frame);
        return {
          name: dot.name,
          at: where && screen(plan, where.floor, where.at),
          width: /** @type {number} */ (widths.get(dot.name)),
          quiet: where !== null && home(dot, view, where),
        };
      }),
    DOT,
    obstacles(view, plan, measure),
    fps,
  );

  return (g, frame) => {
    g.save();
    look(g, aim(null, frame, view.length));
    g.drawImage(page, 0, 0);
    for (const card of view.cards) {
      const pinned = view.events.find((e) => e.kind === 'pin' && e.value === card.name);
      const k = pinned ? passed(frame, pinned.start, pinned.end) : 1;
      laid(g, /** @type {HTMLCanvasElement} */ (faces.get(card.name)), gridAt(card.slot, view.slots), k, card.slot + 60);
    }
    const named = names(frame);
    for (const dot of view.dots) {
      const where = whereabouts(dot, view, frame);
      if (where) mark(g, dot, screen(plan, where.floor, where.at), named.get(dot.name) ?? [], where.alpha, signs);
    }
    view.events.forEach((event, i) => {
      const thing = event.kind === 'circle' ? view.things.find((t) => t.name === event.value) : undefined;
      if (thing) {
        const r = REACH[thing.kind] * plan.scale * RING.x;
        pencilCircle(g, [...screen(plan, thing.floor, thing.at), r, r], smooth(passed(frame, event.start, event.end)), 53 + i);
        return;
      }
      const dot = event.kind === 'circle' ? view.dots.find((d) => d.name === event.value) : undefined;
      const where = dot && whereabouts(dot, view, frame);
      if (!dot || !where) return;
      const name = home(dot, view, where) ? undefined : named.get(dot.name)?.at(-1);
      pencilCircle(g, ringAround(screen(plan, where.floor, where.at), name?.box ?? null), smooth(passed(frame, event.start, event.end)), 53 + i);
    });
    g.restore();
    oldFilm(g, frame, fps);
  };
}

/**
 * Неподвижное: page — бумага, стены, лестницы и поверх них signs — подписи этажей, вещи и надписи. signs отдельно на
 * прозрачном: под именем точки бумага стирает стены, а надписи возвращаются.
 * @param {HouseView} view
 * @param {Layout} plan
 * @param {Measure} measure
 */
function drawing(view, plan, measure) {
  const signs = makeCanvas(W, H, (g) => {
    for (const floor of view.floors) {
      const [x, y] = /** @type {Point} */ (plan.titles.get(floor.name));
      signed(g, floor.title, x, y, TITLE.size, measure);
    }
    for (const thing of view.things) (thing.kind === 'vase' ? vase : nail)(g, plan, thing);
    for (const label of view.labels) {
      const [x, y] = screen(plan, label.floor, label.at);
      signed(g, label.text, x, y, LABEL, measure);
    }
  });
  const page = makeCanvas(W, H, (g) => {
    paper(g);
    for (const floor of view.floors) {
      const boxes = view.rooms.filter((room) => room.floor === floor.name).map((room) => room.box);
      const gaps = view.doors.filter((door) => door.floor === floor.name).map((door) => door.line);
      walls(boxes, gaps).forEach(([a, b], i) => pencilLine(g, screen(plan, floor.name, a), screen(plan, floor.name, b), 1, 101 + i, GRAPHITE));
    }
    for (const stairs of view.stairs) steps(g, plan, stairs);
    g.drawImage(signs, 0, 0);
  });
  return { page, signs };
}

/**
 * Как этажи ложатся в своё место кадра: общий масштаб, начало каждого этажа и середина его подписи. Зависит только
 * от чертежа, поэтому на всех планах дела одинаков; без карточек план стоит посередине кадра.
 * @param {Pick<HouseView, 'floors' | 'rooms' | 'stairs' | 'labels' | 'cards'>} view
 * @returns {Layout}
 */
export function layout(view) {
  const area = view.cards.length ? AREA : WIDE;
  const extents = view.floors.map((floor) => {
    const points = [
      ...[...view.rooms, ...view.stairs].filter((thing) => thing.floor === floor.name).flatMap(({ box: [x, y, w, h] }) => [[x, y], [x + w, y + h]]),
      ...view.labels.filter((label) => label.floor === floor.name).map((label) => label.at),
    ];
    if (!points.length) throw new Error(`на этаже ${floor.name} ничего нет`);
    const xs = points.map(([x]) => x);
    const ys = points.map(([, y]) => y);
    return { name: floor.name, left: Math.min(...xs) - PAD, right: Math.max(...xs) + PAD, top: Math.min(...ys) - PAD, bottom: Math.max(...ys) + PAD };
  });
  const top = Math.min(...extents.map((e) => e.top));
  const bottom = Math.max(...extents.map((e) => e.bottom));
  const wide = extents.reduce((sum, e) => sum + e.right - e.left, 0);
  const gaps = GAP * (extents.length - 1);
  const scale = Math.min((area.width - gaps) / wide, (area.height - TITLE.room) / (bottom - top));
  let x = area.x + (area.width - wide * scale - gaps) / 2;
  const y = area.y + TITLE.room + (area.height - TITLE.room - (bottom - top) * scale) / 2 - top * scale;
  /** @type {Map<string, Point>} */
  const origins = new Map();
  /** @type {Map<string, Point>} */
  const titles = new Map();
  for (const e of extents) {
    origins.set(e.name, [x - e.left * scale, y]);
    titles.set(e.name, [x + ((e.right - e.left) * scale) / 2, y + top * scale - TITLE.room / 2]);
    x += (e.right - e.left) * scale + GAP;
  }
  return { scale, origins, titles };
}

/**
 * Точка плана — в точках кадра.
 * @param {Layout} plan
 * @param {string} floor
 * @param {Point} at
 * @returns {Point}
 */
export function screen(plan, floor, [x, y]) {
  const origin = plan.origins.get(floor);
  if (!origin) throw new Error(`этажа ${floor} на плане нет`);
  return [origin[0] + x * plan.scale, origin[1] + y * plan.scale];
}

/**
 * Стены этажа: края комнат, общие края — одной линией, без проёмов дверей.
 * @param {Rect[]} boxes
 * @param {Segment[]} doors
 * @returns {Segment[]}
 */
export function walls(boxes, doors) {
  /** @type {Map<string, [number, number][]>} */
  const edges = new Map();
  /** @type {Map<string, [number, number][]>} */
  const gaps = new Map();
  /** @type {(into: Map<string, [number, number][]>, axis: 'h' | 'v', at: number, a: number, b: number) => void} */
  const add = (into, axis, at, a, b) => {
    const key = `${axis} ${foot(at)}`;
    into.set(key, [...(into.get(key) ?? []), [foot(Math.min(a, b)), foot(Math.max(a, b))]]);
  };
  for (const [x, y, w, h] of boxes) {
    add(edges, 'h', y, x, x + w);
    add(edges, 'h', y + h, x, x + w);
    add(edges, 'v', x, y, y + h);
    add(edges, 'v', x + w, y, y + h);
  }
  for (const [[x1, y1], [x2, y2]] of doors) {
    if (y1 === y2) add(gaps, 'h', y1, x1, x2);
    else add(gaps, 'v', x1, y1, y2);
  }
  /** @type {Segment[]} */
  const out = [];
  for (const [key, spans] of edges) {
    const [axis, value] = [key[0], Number(key.slice(2))];
    for (const [a, b] of subtract(union(spans), union(gaps.get(key) ?? []))) {
      out.push(axis === 'h' ? [[a, value], [b, value]] : [[value, a], [value, b]]);
    }
  }
  return out;
}

/** Координата плана до тысячной фута: стена соседних комнат одна, даже если её посчитали по-разному. @param {number} value */
function foot(value) {
  return Math.round(value * 1000) / 1000;
}

/** Отрезки одной прямой, слитые там, где касаются. @param {[number, number][]} spans */
function union(spans) {
  /** @type {[number, number][]} */
  const out = [];
  for (const [a, b] of [...spans].sort((p, q) => p[0] - q[0])) {
    const last = out.at(-1);
    if (last && a <= last[1]) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
  }
  return out;
}

/** Отрезки без проёмов. @param {[number, number][]} spans @param {[number, number][]} holes */
function subtract(spans, holes) {
  /** @type {[number, number][]} */
  let out = spans;
  for (const [ha, hb] of holes) {
    out = out.flatMap(([a, b]) => /** @type {[number, number][]} */ ([[a, Math.min(b, ha)], [Math.max(a, hb), b]]).filter(([p, q]) => q > p));
  }
  return out;
}

/**
 * Лестница: тонкие стороны вдоль хода и ступени поперёк; концы пролёта открыты, как вход и выход.
 * @param {CanvasRenderingContext2D} g
 * @param {Layout} plan
 * @param {HouseView['stairs'][number]} stairs
 */
function steps(g, plan, { floor, box: [x, y, w, h], run, steps: count }) {
  /** @type {Segment[]} */
  const lines = run === 'y' ? [[[x, y], [x, y + h]], [[x + w, y], [x + w, y + h]]] : [[[x, y], [x + w, y]], [[x, y + h], [x + w, y + h]]];
  for (let i = 1; i < count; i++) {
    const k = i / count;
    lines.push(run === 'y' ? [[x, y + h * k], [x + w, y + h * k]] : [[x + w * k, y], [x + w * k, y + h]]);
  }
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.strokeStyle = GRAPHITE;
  g.globalAlpha = 0.7;
  g.lineWidth = 2.5;
  for (const [a, b] of lines) {
    g.beginPath();
    g.moveTo(...screen(plan, floor, a));
    g.lineTo(...screen(plan, floor, b));
    g.stroke();
  }
  g.restore();
}

/**
 * Ваза с цветами сверху: лепестки вокруг горла, тем же карандашом, что и стены.
 * @param {CanvasRenderingContext2D} g
 * @param {Layout} plan
 * @param {HouseThing} thing
 */
function vase(g, plan, { floor, at }) {
  const [x, y] = screen(plan, floor, at);
  const ring = (/** @type {number} */ cx, /** @type {number} */ cy, /** @type {number} */ r) => {
    g.beginPath();
    g.arc(cx, cy, r * plan.scale, 0, 2 * Math.PI);
    g.stroke();
  };
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.strokeStyle = g.fillStyle = INK;
  g.lineWidth = 3;
  for (let i = 0; i < VASE.petals; i++) {
    const angle = (2 * Math.PI * i) / VASE.petals;
    const reach = VASE.reach * plan.scale;
    ring(x + reach * Math.cos(angle), y + reach * Math.sin(angle), VASE.petal);
  }
  g.beginPath();
  g.arc(x, y, VASE.r * plan.scale, 0, 2 * Math.PI);
  g.fill();
  g.restore();
}

/**
 * Гвоздь у лестницы: шляпка и стержень.
 * @param {CanvasRenderingContext2D} g
 * @param {Layout} plan
 * @param {HouseThing} thing
 */
function nail(g, plan, { floor, at }) {
  const [x, y] = screen(plan, floor, at);
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.strokeStyle = g.fillStyle = INK;
  g.lineWidth = 4;
  g.lineCap = 'round';
  g.beginPath();
  g.moveTo(x, y);
  g.lineTo(x - NAIL.shank * plan.scale * Math.SQRT1_2, y + NAIL.shank * plan.scale * Math.SQRT1_2);
  g.stroke();
  g.beginPath();
  g.arc(x, y, NAIL.head * plan.scale, 0, 2 * Math.PI);
  g.fill();
  g.restore();
}

/**
 * Где точка в этом кадре: стоит, идёт по пути или ещё не появилась (null).
 * @param {Dot} dot
 * @param {Pick<HouseView, 'events' | 'routes' | 'places'>} view
 * @param {number} frame
 * @returns {Whereabouts | null}
 */
export function whereabouts(dot, view, frame) {
  /** @type {Spot | null} */
  let at = dot.at === null ? null : view.places[dot.at];
  for (const event of view.events) {
    if (event.kind !== 'walk') continue;
    const route = view.routes[String(event.value)];
    if (route.who !== dot.name) continue;
    if (frame < event.start) break;
    const path = route.through.map((name) => view.places[name]);
    if (frame >= event.end) {
      at = /** @type {Spot} */ (path.at(-1));
      continue;
    }
    return along(path, smooth(passed(frame, event.start, event.end)), at === null);
  }
  return at && { floor: at.floor, at: at.at, alpha: 1 };
}

/**
 * Точка у себя: стоит в комнате, которую подпись плана называет её же именем, — тогда имя у точки не нужно.
 * @param {Dot} dot
 * @param {Pick<HouseView, 'rooms' | 'labels'>} view
 * @param {Spot} where
 */
export function home(dot, view, where) {
  /** @type {(box: Rect, at: Point) => boolean} */
  const holds = ([x, y, w, h], [px, py]) => px >= x && px <= x + w && py >= y && py <= y + h;
  const room = view.rooms.find((r) => r.floor === where.floor && holds(r.box, where.at));
  return room !== undefined && view.labels.some((l) => l.floor === where.floor && l.text === dot.label && holds(room.box, l.at));
}

/**
 * Место на пути, пройденном на долю k. Переход на другой этаж — по лестнице: точка гаснет на одном этаже и проступает
 * на другом; входящая в дом точка проступает в начале пути.
 * @param {Spot[]} path
 * @param {number} k
 * @param {boolean} entering
 * @returns {Whereabouts}
 */
export function along(path, k, entering) {
  const legs = path.slice(1).map((to, i) => {
    const from = path[i];
    return { from, to, length: from.floor === to.floor ? Math.hypot(to.at[0] - from.at[0], to.at[1] - from.at[1]) : STAIRS_FT };
  });
  const total = legs.reduce((sum, leg) => sum + leg.length, 0);
  const appear = entering ? clamp((k * total) / APPEAR_FT) : 1;
  let left = k * total;
  for (const [i, leg] of legs.entries()) {
    if (left > leg.length && i < legs.length - 1) {
      left -= leg.length;
      continue;
    }
    const t = leg.length > 0 ? clamp(left / leg.length) : 1;
    if (leg.from.floor !== leg.to.floor) {
      const there = t >= 0.5 ? leg.to : leg.from;
      return { floor: there.floor, at: there.at, alpha: appear * Math.abs(2 * t - 1) };
    }
    const at = /** @type {Point} */ ([lerp(leg.from.at[0], leg.to.at[0], t), lerp(leg.from.at[1], leg.to.at[1], t)]);
    return { floor: leg.from.floor, at, alpha: appear };
  }
  const last = /** @type {Spot} */ (path.at(-1));
  return { floor: last.floor, at: last.at, alpha: appear };
}

/**
 * Середина карточки рядом с планом: сетка по столбцам слева направо, затем вниз.
 * @param {number} slot
 * @param {number} count сколько карточек у дела
 * @returns {[number, number]}
 */
export function gridAt(slot, count) {
  const { y, dy } = count > GRID.roomy ? GRID.tight : GRID;
  return [GRID.x + (slot % GRID.columns) * GRID.dx, y + Math.floor(slot / GRID.columns) * dy];
}

/**
 * Точка человека тушью и её имя там, где ему нашлось место (names.js): если имя легло на стену, стена под буквами
 * стёрта настолько, насколько имя проступило, а надписи плана (signs) остаются; отнесённое имя держится за точку
 * выноской.
 * @param {CanvasRenderingContext2D} g
 * @param {Dot} dot
 * @param {Point} at
 * @param {Name[]} names
 * @param {number} alpha
 * @param {HTMLCanvasElement} signs
 */
function mark(g, dot, [x, y], names, alpha, signs) {
  if (alpha <= 0) return;
  g.save();
  for (const { box, leader, alpha: shown } of names) {
    g.globalAlpha = alpha * shown;
    // Стена под именем бледнеет, пока имя проступает: бумага поверх неё с той же яркостью, надписи возвращаются.
    const [l, t, r, b] = grow(box, NAME.pad);
    g.save();
    g.beginPath();
    g.roundRect(l, t, r - l, b - t, NAME.pad);
    g.clip();
    paper(g);
    g.drawImage(signs, 0, 0);
    g.restore();
    if (leader) {
      g.save();
      g.globalCompositeOperation = 'multiply';
      g.strokeStyle = GRAPHITE;
      g.lineWidth = LEADER;
      g.lineCap = 'round';
      g.beginPath();
      g.moveTo(...leader[0]);
      g.lineTo(...leader[1]);
      g.stroke();
      g.restore();
    }
    handwriting(g, dot.label, box[0], (box[1] + box[3]) / 2 + DOT.size * 0.3, DOT.size, 1);
  }
  g.globalAlpha = alpha;
  g.fillStyle = INK;
  g.beginPath();
  g.arc(x, y, DOT.r, 0, 2 * Math.PI);
  g.fill();
  g.restore();
}

/**
 * Красный овал вокруг точки вместе с её именем, где бы оно ни лежало; box null — имени нет, овал вокруг одной точки.
 * @param {Point} at
 * @param {Box | null} box
 * @returns {[number, number, number, number]}
 */
export function ringAround([x, y], box) {
  if (box === null) return [x, y, DOT.r * RING.alone, DOT.r * RING.alone];
  const [l, t, r, b] = [Math.min(x - DOT.r, box[0]), Math.min(y - DOT.r, box[1]), Math.max(x + DOT.r, box[2]), Math.max(y + DOT.r, box[3])];
  return [(l + r) / 2, (t + b) / 2, ((r - l) / 2) * RING.x, (b - t) * RING.y];
}

/**
 * Всё неподвижное, чего имя точки не должно задевать, в точках кадра: стены, подписи этажей и комнат, вещи,
 * лестницы; и граница — место плана в кадре.
 * @param {Pick<HouseView, 'floors' | 'rooms' | 'doors' | 'stairs' | 'things' | 'labels' | 'cards'>} view
 * @param {Layout} plan
 * @param {Measure} measure
 * @returns {Obstacles}
 */
export function obstacles(view, plan, measure) {
  /** @type {(x: number, y: number, text: string, size: number) => Box} */
  const text = (x, y, words, size) => {
    const half = measure(words, size) / 2;
    return [x - half, y - size / 2, x + half, y + size / 2];
  };
  const walled = view.floors.flatMap((floor) => {
    const boxes = view.rooms.filter((room) => room.floor === floor.name).map((room) => room.box);
    const gaps = view.doors.filter((door) => door.floor === floor.name).map((door) => door.line);
    return walls(boxes, gaps).map(([a, b]) => /** @type {Segment} */ ([screen(plan, floor.name, a), screen(plan, floor.name, b)]));
  });
  const titles = view.floors.map((floor) => {
    const [x, y] = /** @type {Point} */ (plan.titles.get(floor.name));
    return text(x, y, floor.title, TITLE.size);
  });
  const labels = view.labels.map((label) => text(...screen(plan, label.floor, label.at), label.text, LABEL));
  const things = view.things.map(({ floor, at, kind }) => {
    const [x, y] = screen(plan, floor, at);
    const reach = REACH[kind] * plan.scale;
    return /** @type {Box} */ (kind === 'vase' ? [x - reach, y - reach, x + reach, y + reach] : [x - reach, y - NAIL.head * plan.scale, x + NAIL.head * plan.scale, y + reach]);
  });
  const flights = view.stairs.map(({ floor, box: [x, y, w, h] }) => /** @type {Box} */ ([...screen(plan, floor, [x, y]), ...screen(plan, floor, [x + w, y + h])]));
  const area = view.cards.length ? AREA : WIDE;
  return { walls: walled, boxes: [...titles, ...labels, ...things, ...flights], bounds: [area.x, area.y, area.x + area.width, area.y + area.height] };
}

// Камера над листом: весь лист целиком или крупно его часть с медленным наездом.
import { H, W, clamp, lerp, passed, smooth } from './kit.js';

/** @typedef {{ x: number, y: number, width: number, height: number }} Box */

const ROOM = 0.14; // поля вокруг того, что взято крупно, — доля кадра
const MOST = 2.6; // крупнее бумага рвётся на зерно
const PUSH = 0.04; // на столько наезжаем за план, когда берём крупно: весь лист весь и остаётся в кадре
export const SLICE = 0.1; // край кадра не режет карточку: от неё видно не больше этой доли или не меньше остатка
const STEP = 0.01; // шаг, которым крупный план ищет масштаб, где ничего не разрезано

/**
 * Где на кадре окажется лист: масштаб и сдвиг. box — что взять крупно, null — весь лист, без наезда. solids — то, что
 * край кадра резать не должен, например карточки: каждая в кадре почти целиком или почти вся за краем.
 * @param {Box | null} box
 * @param {number} frame
 * @param {number} length
 * @param {Box[]} [solids]
 */
export function aim(box, frame, length, solids = []) {
  const [base, push] = box === null ? [1, 0] : closeUp(box, solids);
  const zoom = base * lerp(1, 1 + push, smooth(passed(frame, 0, length - 1)));
  const [x, y] = middle(box, zoom);
  return { zoom, x: W / 2 - x * zoom, y: H / 2 - y * zoom };
}

/**
 * Масштаб крупного плана в начале и наезд: с полями ROOM, а если так край кадра режет что-то из solids — крупнее, пока
 * взятое крупно ещё целиком в кадре в конце наезда. Режет при любом масштабе только наезд — план стоит без наезда:
 * наезд украшает, разрезанная карточка портит. Режет и без наезда — отказ: такой план кадром не снять.
 * @param {Box} box
 * @param {Box[]} solids
 * @returns {[number, number]} масштаб и наезд
 */
function closeUp(box, solids) {
  const base = Math.max(1, Math.min(MOST, W / (box.width * (1 + 2 * ROOM)), H / (box.height * (1 + 2 * ROOM))));
  for (const push of [PUSH, 0]) {
    const most = Math.max(base, Math.min(MOST, W / box.width, H / box.height) / (1 + push));
    for (let zoom = base; zoom <= most + 1e-9; zoom += STEP)
      if (whole(box, solids, zoom) && whole(box, solids, zoom * (1 + push))) return [zoom, push];
  }
  throw new Error(`крупно ${Math.round(box.width)}×${Math.round(box.height)} у (${Math.round(box.x)}, ${Math.round(box.y)}): край кадра режет карточку при любом масштабе`);
}

/** Ничего из solids край кадра не режет. @type {(box: Box, solids: Box[], zoom: number) => boolean} */
function whole(box, solids, zoom) {
  const [cx, cy] = middle(box, zoom);
  const [left, top, right, bottom] = [cx - W / (2 * zoom), cy - H / (2 * zoom), cx + W / (2 * zoom), cy + H / (2 * zoom)];
  return solids.every((solid) => {
    const w = Math.max(0, Math.min(solid.x + solid.width, right) - Math.max(solid.x, left));
    const h = Math.max(0, Math.min(solid.y + solid.height, bottom) - Math.max(solid.y, top));
    const seen = (w * h) / (solid.width * solid.height);
    return seen <= SLICE || seen >= 1 - SLICE;
  });
}

/** Середина кадра на листе. Край листа в кадр не попадает: середина держится не ближе полукадра от края.
 * @type {(box: Box | null, zoom: number) => [number, number]} */
function middle(box, zoom) {
  const [cx, cy] = box === null ? [W / 2, H / 2] : [box.x + box.width / 2, box.y + box.height / 2];
  return [clamp(cx, W / (2 * zoom), W - W / (2 * zoom)), clamp(cy, H / (2 * zoom), H - H / (2 * zoom))];
}

/**
 * Поставить камеру.
 * @param {CanvasRenderingContext2D} g
 * @param {{ zoom: number, x: number, y: number }} at
 */
export function look(g, { zoom, x, y }) {
  g.translate(x, y);
  g.scale(zoom, zoom);
}

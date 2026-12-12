// Камера над листом: весь лист целиком или крупно его часть с медленным наездом.
import { H, W, clamp, lerp, passed, smooth } from './kit.js';

/** @typedef {{ x: number, y: number, width: number, height: number }} Box */

const ROOM = 0.14; // поля вокруг того, что взято крупно, — доля кадра
const MOST = 2.6; // крупнее бумага рвётся на зерно
const PUSH = 0.04; // на столько наезжаем за план, когда берём крупно: весь лист весь и остаётся в кадре

/**
 * Где на кадре окажется лист: масштаб и сдвиг. box — что взять крупно, null — весь лист, без наезда.
 * @param {Box | null} box
 * @param {number} frame
 * @param {number} length
 */
export function aim(box, frame, length) {
  const base = box === null ? 1 : Math.min(MOST, W / (box.width * (1 + 2 * ROOM)), H / (box.height * (1 + 2 * ROOM)));
  const push = box === null ? 0 : PUSH;
  const zoom = Math.max(1, base) * lerp(1, 1 + push, smooth(passed(frame, 0, length - 1)));
  const [cx, cy] = box === null ? [W / 2, H / 2] : [box.x + box.width / 2, box.y + box.height / 2];
  // Край листа в кадр не попадает: середина держится не ближе полукадра от края.
  const x = clamp(cx, W / (2 * zoom), W - W / (2 * zoom));
  const y = clamp(cy, H / (2 * zoom), H - H / (2 * zoom));
  return { zoom, x: W / 2 - x * zoom, y: H / 2 - y * zoom };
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

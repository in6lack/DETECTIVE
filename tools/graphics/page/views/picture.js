// Иллюстрация: медленный наезд, погода, вспышка, затемнение.
import { loadDrawing } from '../drawing.js';
import { H, W, clamp, lerp, passed, smooth } from '../kit.js';
import { oldFilm } from '../paper.js';
import { fog, rain } from '../weather.js';

/** @import { Draw, Event, PictureView } from '../types.js' */

const DARK = '8,7,6';
const REACH = 1500; // докуда достаёт свет вспышки

/**
 * @param {PictureView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  const image = await loadDrawing(view.image, view.faces);
  const flashes = view.events.filter((event) => event.kind === 'flash');
  const fades = view.events.filter((event) => event.kind === 'fade');
  return (g, frame) => {
    const { x, y, width, height } = framing(view, image.height / image.width, frame);
    g.drawImage(image, x, y, width, height);
    if (view.weather === 'rain') rain(g, frame / fps);
    if (view.weather === 'fog') fog(g, frame / fps);
    const dark = darkness(view.dim, flashes, frame);
    if (dark > 0) {
      g.fillStyle = `rgba(${DARK},${dark})`;
      g.fillRect(0, 0, W, H);
    }
    for (const event of flashes) {
      const [u, v] = /** @type {[number, number]} */ (event.value);
      flash(g, x + u * width, y + v * height, light(event, frame));
    }
    oldFilm(g, frame, fps);
    const black = blackout(fades, frame);
    if (black > 0) {
      g.fillStyle = `rgba(0,0,0,${black})`;
      g.fillRect(0, 0, W, H);
    }
  };
}

/**
 * Где на кадре лежит картинка: наезд от zoom[0] до zoom[1] на точку focus. Кадр она закрывает всегда.
 * @param {Pick<PictureView, 'zoom' | 'focus' | 'length'>} view
 * @param {number} ratio высота картинки к ширине
 * @param {number} frame
 */
export function framing(view, ratio, frame) {
  const k = smooth(passed(frame, 0, view.length - 1));
  const cover = Math.max(1, H / (W * ratio));
  const width = W * cover * lerp(view.zoom[0], view.zoom[1], k);
  const height = width * ratio;
  return { x: -(width - W) * view.focus[0], y: -(height - H) * view.focus[1], width, height };
}

/**
 * Сила вспышки: вспыхивает разом, гаснет к концу события.
 * @param {Pick<Event, 'start' | 'end'>} event
 * @param {number} frame
 */
export function light(event, frame) {
  return frame < event.start ? 0 : (1 - passed(frame, event.start, event.end)) ** 2;
}

/**
 * Сколько темноты на кадре: она держится до последней вспышки, а нет вспышек — до конца плана.
 * @param {number} dim
 * @param {Pick<Event, 'start' | 'end'>[]} flashes
 * @param {number} frame
 */
export function darkness(dim, flashes, frame) {
  const last = flashes.at(-1);
  if (last && frame >= last.start) return 0;
  return dim * (1 - Math.max(0, ...flashes.map((event) => light(event, frame))));
}

/**
 * Сколько чёрного экрана на кадре: после out он держится, до первого in он уже стоит.
 * @param {Pick<Event, 'value' | 'start' | 'end'>[]} fades
 * @param {number} frame
 */
export function blackout(fades, frame) {
  const fade = fades.findLast((event) => frame >= event.start) ?? fades.at(0);
  if (!fade) return 0;
  const done = smooth(passed(frame, fade.start, fade.end));
  return fade.value === 'out' ? done : 1 - done;
}

/** @type {(g: CanvasRenderingContext2D, x: number, y: number, power: number) => void} */
function flash(g, x, y, power) {
  if (power < 0.01) return;
  const glow = g.createRadialGradient(x, y, 0, x, y, REACH);
  glow.addColorStop(0, `rgba(255,252,242,${clamp(power * 1.6)})`);
  glow.addColorStop(0.25, `rgba(255,250,236,${power})`);
  glow.addColorStop(1, `rgba(255,246,226,${power * 0.7})`);
  g.fillStyle = glow;
  g.fillRect(0, 0, W, H);
}

// Вид диорамы на холсте страницы: «миниатюра» — размытые верх и низ кадра, — тон канала, виньетка и зерно. Сцену
// видеокарта рисует с выдержкой и тоном ACES, а всё после неё — 2D-холст: цели с плавающей точкой и копия кадра на
// видеокарте рисуют один и тот же кадр то так, то эдак на единицу яркости, и план не выходил бы одинаковым (ФТ-15).
import { H, W, clamp, makeCanvas, random } from '../kit.js';

/** @import { DioramaLook } from '../types.js' */

const STOPS = 64; // ступеней маски размытия по высоте кадра
const VIGNETTE_STOPS = 16;
const WARM = '255,246,230'; // тёплая бумага в светах: почти чёрно-белое с сепией
const GRAIN = { scale: 2, shift: 97 }; // зерно крупнее точки вдвое; сдвиг узора от кадра к кадру, точек

/** @param {number} a @param {number} b @param {number} x */
const smoothstep = (a, b, x) => {
  const k = clamp((x - a) / (b - a));
  return k * k * (3 - 2 * k);
};

/**
 * Насколько размыта строка кадра на высоте y (доля от верха): резко у focus, полностью — дальше band[1].
 * @param {Pick<DioramaLook, 'focus' | 'band'>} view
 * @param {number} y
 */
export function softness(view, y) {
  return smoothstep(view.band[0], view.band[1], Math.abs(y - view.focus));
}

/**
 * Проход диорамы: рисует кадр сцены source на холст g.
 * @param {DioramaLook} view
 */
export function makeLook(view) {
  const soft = makeCanvas(W, H);
  const sg = /** @type {CanvasRenderingContext2D} */ (soft.getContext('2d'));
  const mask = sg.createLinearGradient(0, 0, 0, H);
  for (let i = 0; i <= STOPS; i++) mask.addColorStop(i / STOPS, `rgba(0,0,0,${softness(view, i / STOPS)})`);
  const grain = noise(Math.ceil(W / GRAIN.scale) + GRAIN.shift, Math.ceil(H / GRAIN.scale) + GRAIN.shift);
  return (/** @type {CanvasRenderingContext2D} */ g, /** @type {CanvasImageSource} */ source, /** @type {number} */ frame) => {
    g.drawImage(source, 0, 0, W, H);
    if (view.blur > 0) {
      sg.save();
      sg.globalCompositeOperation = 'copy';
      sg.filter = `blur(${view.blur}px)`;
      sg.drawImage(source, 0, 0, W, H);
      sg.restore();
      sg.save();
      sg.globalCompositeOperation = 'destination-in';
      sg.fillStyle = mask;
      sg.fillRect(0, 0, W, H);
      sg.restore();
      g.drawImage(soft, 0, 0);
    }
    g.save();
    g.globalCompositeOperation = 'saturation';
    g.fillStyle = `rgba(128,128,128,${view.mono})`;
    g.fillRect(0, 0, W, H);
    g.globalCompositeOperation = 'multiply';
    g.fillStyle = `rgba(${WARM},${view.mono})`;
    g.fillRect(0, 0, W, H);
    vignette(g, view.vignette);
    if (view.grain > 0) {
      g.globalCompositeOperation = 'overlay';
      g.globalAlpha = view.grain * 4;
      g.imageSmoothingEnabled = false;
      const shift = (frame * GRAIN.shift) % GRAIN.shift;
      g.drawImage(grain, shift, (shift * 3) % GRAIN.shift, W / GRAIN.scale, H / GRAIN.scale, 0, 0, W, H);
    }
    g.restore();
  };
}

/**
 * Виньетка: края темнее середины — по квадрату расстояния, в углах на долю power.
 * @param {CanvasRenderingContext2D} g
 * @param {number} power
 */
function vignette(g, power) {
  if (power <= 0) return;
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.translate(W / 2, H / 2);
  g.scale(W, H);
  const reach = Math.SQRT1_2; // до угла
  const shade = g.createRadialGradient(0, 0, 0, 0, 0, reach);
  for (let i = 0; i <= VIGNETTE_STOPS; i++) {
    const t = i / VIGNETTE_STOPS;
    const light = Math.round(255 * (1 - power * t * t));
    shade.addColorStop(t, `rgb(${light},${light},${light})`);
  }
  g.fillStyle = shade;
  g.fillRect(-0.5, -0.5, 1, 1);
  g.restore();
}

/**
 * Узор зерна: серый шум одного семени.
 * @param {number} width
 * @param {number} height
 */
function noise(width, height) {
  const next = random(width * 7919 + height);
  return makeCanvas(width, height, (g) => {
    const image = g.createImageData(width, height);
    for (let i = 0; i < image.data.length; i += 4) {
      const v = Math.round(next() * 255);
      image.data[i] = image.data[i + 1] = image.data[i + 2] = v;
      image.data[i + 3] = 255;
    }
    g.putImageData(image, 0, 0);
  });
}

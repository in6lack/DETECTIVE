// Погода поверх иллюстрации: дождь и туман.
import { H, W, clamp, lerp, makeCanvas, random, smooth } from './kit.js';

const DROPS = 170;
const SLANT = -0.22; // насколько капля уходит в сторону, пока падает

/**
 * @param {CanvasRenderingContext2D} g
 * @param {number} seconds
 */
export function rain(g, seconds) {
  const next = random(7);
  g.save();
  g.lineCap = 'round';
  for (let i = 0; i < DROPS; i++) {
    const near = next();
    const length = 26 + 60 * near;
    const fall = 900 + 900 * near; // точек кадра в секунду
    const road = H + 2 * length;
    const y = ((next() * road + seconds * fall) % road) - length;
    const x = next() * W * 1.2 + y * SLANT;
    g.lineWidth = 1 + 1.4 * near;
    // Светлая капля видна на тушевых пятнах, тёмная рядом с ней — на бумаге.
    for (const [color, shift] of /** @type {const} */ ([['232,224,204', 0], ['23,18,13', 2]])) {
      g.strokeStyle = `rgba(${color},${0.2 + 0.25 * near})`;
      g.beginPath();
      g.moveTo(x + shift, y);
      g.lineTo(x + shift + length * SLANT, y + length);
      g.stroke();
    }
  }
  g.restore();
}

const CLOUD = { width: 480, height: 270, cells: 6, octaves: 4, thin: 0.34, thick: 0.7, color: [163, 152, 130] };
const LAYERS = [
  { speed: 46, scale: 2.4, alpha: 0.5 }, // speed — точек кадра в секунду
  { speed: 88, scale: 1.6, alpha: 0.3 },
];

/** Полотно тумана: левый и правый края сходятся, поэтому его можно тянуть без конца. */
function makeCloud() {
  const { width, height } = CLOUD;
  const octaves = Array.from({ length: CLOUD.octaves }, (_, k) => noise(CLOUD.cells * 2 ** k, 31 + k));
  return makeCanvas(width, height, (g) => {
    const image = g.createImageData(width, height);
    for (let y = 0; y < height; y++) {
      // Гуще всего — в нижней половине, над самой землёй редеет.
      const low = y / height;
      const band = clamp(low * 2.2) * (1 - clamp((low - 0.7) / 0.6));
      for (let x = 0; x < width; x++) {
        let sum = 0;
        octaves.forEach((value, k) => {
          sum += value(x / width, y / width) / 2 ** (k + 1);
        });
        const thick = clamp((sum - CLOUD.thin) / (CLOUD.thick - CLOUD.thin));
        image.data.set([...CLOUD.color, 255 * thick * band], (y * width + x) * 4);
      }
    }
    g.putImageData(image, 0, 0);
  });
}

/**
 * Плавный шум, который повторяется через единицу по u.
 * @param {number} cells клеток на единицу
 * @param {number} seed
 * @returns {(u: number, v: number) => number}
 */
export function noise(cells, seed) {
  const next = random(seed);
  const values = Array.from({ length: cells * (cells + 2) }, next);
  /** @type {(i: number, j: number) => number} */
  const at = (i, j) => values[(i % cells) + (j % (cells + 2)) * cells];
  return (u, v) => {
    const [x, y] = [u * cells, v * cells];
    const [i, j] = [Math.floor(x), Math.floor(y)];
    const [a, b] = [smooth(x - i), smooth(y - j)];
    return lerp(lerp(at(i, j), at(i + 1, j), a), lerp(at(i, j + 1), at(i + 1, j + 1), a), b);
  };
}

/** @type {HTMLCanvasElement | undefined} */
let cloud;

/**
 * @param {CanvasRenderingContext2D} g
 * @param {number} seconds
 */
export function fog(g, seconds) {
  cloud ??= makeCloud();
  g.save();
  g.imageSmoothingQuality = 'high';
  for (const { speed, scale, alpha } of LAYERS) {
    const width = W * scale;
    const height = H * 1.15;
    g.globalAlpha = alpha;
    for (let x = -((seconds * speed) % width); x < W; x += width) g.drawImage(cloud, x, H - height, width, height);
  }
  g.restore();
}

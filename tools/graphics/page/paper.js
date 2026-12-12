// Лист Киры: старая бумага, почерк, карандаш — и плёнка поверх всего кадра.
import { H, HAND, INK, RED, W, clamp, lerp, loadImage, makeCanvas, random } from './kit.js';

const MARGIN = 60; // бумага выходит за кадр, чтобы её края не было видно
const CIRCLE_STEPS = 70;
const GRAINS = 5; // столько рисунков зерна сменяют друг друга
const GRAIN_FPS = 12;

/** @type {HTMLImageElement | undefined} */
let sheet;

export async function loadPaper() {
  sheet ??= await loadImage(new URL('./assets/paper.jpg', import.meta.url));
}

/** @param {CanvasRenderingContext2D} g */
export function paper(g) {
  if (!sheet) throw new Error('бумага не загружена');
  const width = W + 2 * MARGIN;
  const height = (width * sheet.height) / sheet.width;
  g.drawImage(sheet, -MARGIN, (H - height) / 2, width, height);
}

/**
 * Строка, которую пишут: открывается слева направо, край пера мягкий. y — линия строки, k — сколько уже написано.
 * @param {CanvasRenderingContext2D} g
 * @param {string} text
 * @param {number} x
 * @param {number} y
 * @param {number} size
 * @param {number} k
 * @param {string} hand шрифт руки
 */
export function handwriting(g, text, x, y, size, k, hand = HAND) {
  if (k <= 0) return;
  const pad = size / 4;
  const base = size * 2.2;
  const height = size * 3.4;
  const font = `${size}px "${hand}"`;
  g.save();
  g.font = font;
  const width = g.measureText(text).width + 2 * pad;
  g.restore();
  const line = makeCanvas(Math.ceil(width), Math.ceil(height), (q) => {
    q.font = font;
    q.fillStyle = q.strokeStyle = INK;
    q.lineWidth = size / 27;
    q.lineJoin = 'round';
    q.fillText(text, pad, base);
    q.strokeText(text, pad, base);
    if (k >= 1) return;
    const edge = width * k;
    const pen = q.createLinearGradient(edge - 14, 0, edge + 4, 0);
    pen.addColorStop(0, '#000');
    pen.addColorStop(1, 'rgba(0,0,0,0)');
    q.globalCompositeOperation = 'destination-in';
    q.fillStyle = pen;
    q.fillRect(0, 0, width, height);
  });
  g.drawImage(line, x - pad, y - base);
}

/**
 * Красный карандаш обводит место двумя рваными овалами; k — сколько уже обведено.
 * @param {CanvasRenderingContext2D} g
 * @param {[number, number, number, number]} place середина и полуоси
 * @param {number} k
 * @param {number} seed
 */
export function pencilCircle(g, [x, y, rx, ry], k, seed) {
  if (k <= 0) return;
  const next = random(seed);
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.strokeStyle = RED;
  g.lineCap = 'round';
  for (let pass = 0; pass < 2; pass++) {
    const drawn = clamp(k * 2 - pass);
    const shake = next() * 6;
    /** @type {[number, number] | undefined} */
    let last;
    for (let i = 0; i <= CIRCLE_STEPS * drawn; i++) {
      const u = i / CIRCLE_STEPS;
      const angle = -2.3 + u * 6.6 + pass * 0.25;
      const swell = 1 + 0.025 * Math.sin(u * 9 + shake) + pass * 0.03;
      /** @type {[number, number]} */
      const point = [
        x + Math.cos(angle) * rx * swell + Math.sin(u * 23 + shake) * 2,
        y + Math.sin(angle) * ry * swell + Math.cos(u * 19 + shake) * 2,
      ];
      if (last) {
        g.globalAlpha = 0.55 + 0.35 * next();
        g.lineWidth = 5 + 2.5 * next();
        g.beginPath();
        g.moveTo(...last);
        g.lineTo(...point);
        g.stroke();
      }
      last = point;
    }
  }
  g.restore();
}

/**
 * Карандаш ведёт линию от a к b в два нажима, по умолчанию красный; k — сколько уже проведено.
 * @param {CanvasRenderingContext2D} g
 * @param {[number, number]} a
 * @param {[number, number]} b
 * @param {number} k
 * @param {number} seed
 * @param {string} [color]
 */
export function pencilLine(g, [ax, ay], [bx, by], k, seed, color = RED) {
  if (k <= 0) return;
  const next = random(seed);
  const length = Math.hypot(bx - ax, by - ay);
  const steps = Math.max(2, Math.ceil(length / 14));
  const [nx, ny] = [-(by - ay) / length, (bx - ax) / length]; // поперёк линии
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.strokeStyle = color;
  g.lineCap = 'round';
  for (let pass = 0; pass < 2; pass++) {
    const shake = next() * 6;
    /** @type {[number, number] | undefined} */
    let last;
    for (let i = 0; i <= steps * k; i++) {
      const u = i / steps;
      const off = Math.sin(u * 17 + shake) * 1.5 + (pass - 0.5) * 2.5;
      /** @type {[number, number]} */
      const point = [lerp(ax, bx, u) + nx * off, lerp(ay, by, u) + ny * off];
      if (last) {
        g.globalAlpha = 0.55 + 0.35 * next();
        g.lineWidth = 4 + 2 * next();
        g.beginPath();
        g.moveTo(...last);
        g.lineTo(...point);
        g.stroke();
      }
      last = point;
    }
  }
  g.restore();
}

/**
 * Галочка тушью; k — сколько уже проведено.
 * @param {CanvasRenderingContext2D} g
 * @param {[number, number]} place
 * @param {number} k
 */
export function inkTick(g, [x, y], k) {
  if (k <= 0) return;
  const down = clamp(k * 3);
  const up = clamp(k * 1.5 - 0.5);
  g.save();
  g.strokeStyle = INK;
  g.lineWidth = 9;
  g.lineCap = g.lineJoin = 'round';
  g.beginPath();
  g.moveTo(x, y);
  g.lineTo(x + 24 * down, y + 30 * down);
  if (up > 0) g.lineTo(x + lerp(24, 78, up), y + lerp(30, -44, up));
  g.stroke();
  g.restore();
}

/** @type {{ vignette: HTMLCanvasElement, grain: HTMLCanvasElement[] } | undefined} */
let film;

function makeFilm() {
  const width = W / 2;
  const height = H / 2;
  const vignette = makeCanvas(width, height, (g) => {
    const shade = g.createRadialGradient(width / 2, height / 2, 220, width / 2, height / 2, 620);
    shade.addColorStop(0, '#fff');
    shade.addColorStop(1, '#8f8672');
    g.fillStyle = shade;
    g.fillRect(0, 0, width, height);
  });
  const grain = Array.from({ length: GRAINS }, (_, i) =>
    makeCanvas(width, height, (g) => {
      const next = random((i + 1) * 77);
      const image = g.createImageData(width, height);
      for (let at = 0; at < image.data.length; at += 4) {
        image.data.fill(128 + (next() + next() - 1) * 110, at, at + 3);
        image.data[at + 3] = 255;
      }
      g.putImageData(image, 0, 0);
    }),
  );
  return { vignette, grain };
}

/**
 * Старая плёнка: зерно и тёмные углы.
 * @param {CanvasRenderingContext2D} g
 * @param {number} frame
 * @param {number} fps
 */
export function oldFilm(g, frame, fps) {
  film ??= makeFilm();
  g.save();
  g.globalCompositeOperation = 'multiply';
  g.drawImage(film.vignette, 0, 0, W, H);
  g.globalCompositeOperation = 'overlay';
  g.globalAlpha = 0.12;
  g.drawImage(film.grain[Math.floor((frame / fps) * GRAIN_FPS) % GRAINS], 0, 0, W, H);
  g.restore();
}

// Карточки людей рукой Киры: портрет, подпись, булавка. Ими пользуются лист Киры и план дома.
import { loadDrawing } from './drawing.js';
import { INK, clamp, easeOut, fit, lerp, makeCanvas, random } from './kit.js';
import { handwriting } from './paper.js';

/** @import { SheetCard } from './types.js' */
/** @import { Box } from './camera.js' */
/** @import { Measure } from './kit.js' */

export const CARD = { width: 276, height: 230, photo: 150, pad: 12, size: 40 };
export const FACE = { card: '#eee5d0', back: '#ddd0b4', edge: 'rgba(60,45,30,0.45)', shadow: 'rgba(40,28,15,0.35)' };
const TILT = 0.06; // карточки лежат чуть вкривь

/**
 * Карточка ложится на лист: k — сколько уже легла.
 * @param {CanvasRenderingContext2D} g
 * @param {HTMLCanvasElement} face
 * @param {[number, number]} at
 * @param {number} k
 * @param {number} seed
 */
export function laid(g, face, [x, y], k, seed) {
  if (k <= 0) return;
  const settle = easeOut(k);
  g.save();
  g.translate(x, y);
  g.rotate((random(seed + 5)() - 0.5) * TILT);
  g.scale(lerp(1.15, 1, settle), lerp(1.15, 1, settle));
  g.globalAlpha = clamp(k * 2);
  g.shadowColor = FACE.shadow;
  g.shadowBlur = lerp(30, 14, settle);
  g.shadowOffsetX = lerp(16, 5, settle);
  g.shadowOffsetY = lerp(22, 7, settle);
  g.drawImage(face, -face.width / 2, -face.height / 2);
  g.restore();
}

/**
 * Лицо карточки человека: портрет и подпись.
 * @param {SheetCard} card
 * @param {Measure} measure
 * @param {number} smallest
 */
export async function cardFace(card, measure, smallest) {
  const image = card.image ? await loadDrawing(card.image, card.faces) : null;
  const size = fit(card.title, CARD.width - 2 * CARD.pad, CARD.size, smallest, measure);
  const photo = { x: CARD.pad, y: CARD.pad, width: CARD.width - 2 * CARD.pad, height: CARD.photo };
  return makeCanvas(CARD.width, CARD.height, (g) => {
    blank(g, FACE.card, CARD.width, CARD.height);
    portrait(g, image, card, photo);
    signed(g, card.title, CARD.width / 2, CARD.pad + CARD.photo + (CARD.height - CARD.photo - CARD.pad) / 2, size, measure);
    pin(g, CARD.width / 2, 12);
  });
}

/** @type {(g: CanvasRenderingContext2D, color: string, width: number, height: number) => void} */
export function blank(g, color, width, height) {
  g.fillStyle = color;
  g.fillRect(0, 0, width, height);
  g.strokeStyle = FACE.edge;
  g.lineWidth = 2;
  g.strokeRect(1, 1, width - 2, height - 2);
}

/**
 * Портрет — кусок иллюстрации, закрывающий окно; нет картинки — что на ней будет.
 * @param {CanvasRenderingContext2D} g
 * @param {HTMLImageElement | HTMLCanvasElement | null} image
 * @param {SheetCard} card
 * @param {Box} box
 */
export function portrait(g, image, card, box) {
  g.save();
  if (image) {
    const [left, top, width, height] = card.crop ?? [0.25, 0, 0.5, 1];
    const [sx, sy, sw, sh] = [left * image.width, top * image.height, width * image.width, height * image.height];
    const scale = Math.max(box.width / sw, box.height / sh);
    const [w, h] = [box.width / scale, box.height / scale];
    g.filter = 'grayscale(1) contrast(1.08)';
    g.globalCompositeOperation = 'multiply';
    g.drawImage(image, sx + (sw - w) / 2, sy + (sh - h) / 2, w, h, box.x, box.y, box.width, box.height);
  } else {
    g.fillStyle = INK;
    g.font = `22px "Segoe UI", sans-serif`;
    g.textAlign = 'center';
    const words = `[${card.missing ?? card.title}]`.split(' ');
    let line = '';
    let y = box.y + 40;
    for (const word of words) {
      if (g.measureText(`${line} ${word}`).width > box.width - 10 && line) {
        g.fillText(line, box.x + box.width / 2, y);
        line = word;
        y += 28;
      } else line = line ? `${line} ${word}` : word;
    }
    g.fillText(line, box.x + box.width / 2, y);
  }
  g.restore();
  g.strokeStyle = FACE.edge;
  g.lineWidth = 2;
  g.strokeRect(box.x, box.y, box.width, box.height);
}

/**
 * Надпись рукой Киры, по середине x; y — середина строки.
 * @param {CanvasRenderingContext2D} g
 * @param {string} text
 * @param {number} x
 * @param {number} y
 * @param {number} size
 * @param {Measure} measure
 */
export function signed(g, text, x, y, size, measure) {
  handwriting(g, text, x - measure(text, size) / 2, y + size * 0.3, size, 1);
}

/** Булавка. @type {(g: CanvasRenderingContext2D, x: number, y: number) => void} */
export function pin(g, x, y) {
  g.save();
  g.fillStyle = INK;
  g.beginPath();
  g.arc(x, y, 7, 0, 2 * Math.PI);
  g.fill();
  g.fillStyle = 'rgba(255,255,255,0.5)';
  g.beginPath();
  g.arc(x - 2, y - 2, 2, 0, 2 * Math.PI);
  g.fill();
  g.restore();
}

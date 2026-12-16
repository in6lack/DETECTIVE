// Лист лиц: картинка целиком с номерами овалов и каждое лицо крупно — слева как нарисовано, справа под углём. По нему
// овалы проверяют до того, как картинка попадёт в план. Кадр 0 — вся картинка, кадр N — лицо N.
import { EDGE, loadDrawing } from '../drawing.js';
import { H, RED, SANS, W } from '../kit.js';

/** @import { Draw, Face, FacesView } from '../types.js' */
/** @typedef {{ x: number, y: number, width: number, height: number }} Box */
/** @typedef {HTMLImageElement | HTMLCanvasElement} Drawing */

const ROOM = 2.4; // сколько полуосей лица видно в каждую сторону от его середины
const PEN = { width: 3, dash: [10, 7] };
const NUMBER = { size: 60, pad: 8, gap: 8 }; // номер овала — белым на красной плашке
const GROUND = '#1b1b1b';

/**
 * @param {FacesView} view
 * @returns {Promise<Draw>}
 */
export async function open(view) {
  const plain = await loadDrawing(view.image, []);
  const smudged = await loadDrawing(view.image, view.faces);
  return (g, frame) => {
    g.fillStyle = GROUND;
    g.fillRect(0, 0, W, H);
    if (frame === 0) whole(g, plain, view.faces);
    else close(g, plain, smudged, view.faces[frame - 1]);
  };
}

/**
 * Картинка целиком и все овалы на ней, под номерами.
 * @param {CanvasRenderingContext2D} g
 * @param {Drawing} image
 * @param {Face[]} faces
 */
function whole(g, image, faces) {
  const scale = Math.min(W / image.width, H / image.height);
  const box = { x: (W - image.width * scale) / 2, y: (H - image.height * scale) / 2, width: image.width * scale, height: image.height * scale };
  g.drawImage(image, box.x, box.y, box.width, box.height);
  faces.forEach((face, i) => {
    const [x, y, rx, ry] = outline(g, face, box);
    const text = String(i + 1);
    g.font = `600 ${NUMBER.size}px "${SANS}"`;
    const width = g.measureText(text).width + 2 * NUMBER.pad;
    const right = x + rx * EDGE[1] + NUMBER.gap;
    const left = right + width < W ? right : x - rx * EDGE[1] - NUMBER.gap - width;
    const top = Math.max(0, y - ry - NUMBER.size / 2);
    g.fillStyle = RED;
    g.fillRect(left, top, width, NUMBER.size);
    g.fillStyle = '#fff';
    g.textBaseline = 'middle';
    g.fillText(text, left + NUMBER.pad, top + NUMBER.size / 2);
  });
}

/**
 * Лицо крупно: слева — рисунок и граница угля на нём, справа — что увидит зритель.
 * @param {CanvasRenderingContext2D} g
 * @param {Drawing} plain
 * @param {Drawing} smudged
 * @param {Face} face
 */
function close(g, plain, smudged, face) {
  const half = { width: W / 2, height: H };
  const part = around(face, plain.width, plain.height, half.width / half.height);
  for (const [image, left] of /** @type {[Drawing, number][]} */ ([[plain, 0], [smudged, half.width]])) {
    g.save();
    g.beginPath();
    g.rect(left, 0, half.width, half.height);
    g.clip();
    const scale = half.height / part.height;
    const box = { x: left - part.x * scale, y: -part.y * scale, width: image.width * scale, height: image.height * scale };
    g.drawImage(image, box.x, box.y, box.width, box.height);
    if (image === plain) outline(g, face, box);
    g.restore();
  }
}

/**
 * Кусок картинки вокруг лица, в её точках: лицо посередине, вокруг — столько же, чтобы увидеть промах; пропорции —
 * клетки листа. За край картинки кусок заходит: там пусто.
 * @param {Pick<Face, 'at' | 'size'>} face
 * @param {number} width
 * @param {number} height
 * @param {number} aspect ширина клетки в долях её высоты
 * @returns {Box}
 */
export function around({ at, size }, width, height, aspect) {
  const [rx, ry] = [size[0] * width * ROOM, size[1] * height * ROOM];
  const tall = Math.max(ry, rx / aspect);
  return { x: at[0] * width - tall * aspect, y: at[1] * height - tall, width: 2 * tall * aspect, height: 2 * tall };
}

/**
 * Овал лица на картинке, что лежит в box: сплошная линия — где уголь кроет целиком, пунктир — где он сходит на нет.
 * @param {CanvasRenderingContext2D} g
 * @param {Face} face
 * @param {Box} box
 * @returns {[number, number, number, number]} середина и полуоси в точках кадра
 */
function outline(g, { at, size }, box) {
  const [x, y] = [box.x + at[0] * box.width, box.y + at[1] * box.height];
  const [rx, ry] = [size[0] * box.width, size[1] * box.height];
  g.strokeStyle = RED;
  g.lineWidth = PEN.width;
  EDGE.forEach((edge, i) => {
    g.setLineDash(i === 0 ? [] : PEN.dash);
    g.beginPath();
    g.ellipse(x, y, rx * edge, ry * edge, 0, 0, 2 * Math.PI);
    g.stroke();
  });
  g.setLineDash([]);
  return [x, y, rx, ry];
}

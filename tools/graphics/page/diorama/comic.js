// Вид комикса на холсте страницы (docs/TZ/shorts.md, «Вид комикса»): кадр сцены — в панель на весь кадр с полями
// бумаги и рамкой, тон — в тушь и растр. Темнее порога black — сплошная тушь, светлее white — чистая бумага, между ними
// — точки под углом: до половины тона растут чёрные точки в узлах сетки, дальше — сжимаются белые просветы между ними.
// Слова под планом — на панели: закадровый голос — в подписях внизу, реплика фигурки — в пузыре с хвостом к её голове.
import { H, TYPED, W, clamp, fit, makeCanvas, measurer } from '../kit.js';
import { wrap } from '../views/card.js';

/** @import { ComicLook, Spoken, Thing } from '../types.js' */

// Подпись: поля, промежуток между подписями и интерлиньяж — доли кегля; рамка и отступ от края панели — точки
const BOX = { pad: 0.5, gap: 0.45, lead: 1.2, stroke: 4, inset: 26 };
// Пузырь: поля — доля ширины, высота овала — к высоте строк и не ниже low ширины; подъём над головой — доля высоты кадра
const BALLOON = { pad: 0.16, aspect: 1.25, low: 0.2, stroke: 5, lift: 0.07, tail: 0.18, gap: 14 };
const LUMA = [0.2126, 0.7152, 0.0722];

/**
 * Где на панели узел растра и просвет: расстояния от каждой точки панели до ближайшего узла и до ближайшего угла клетки.
 * @param {number} width
 * @param {number} height
 * @param {number} cell
 * @param {number} angle градусы
 */
export function screen(width, height, cell, angle) {
  const [cos, sin] = [Math.cos((angle * Math.PI) / 180), Math.sin((angle * Math.PI) / 180)];
  const node = new Float32Array(width * height);
  const gap = new Float32Array(width * height);
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) {
      const u = (x * cos + y * sin) / cell;
      const v = (y * cos - x * sin) / cell;
      const i = y * width + x;
      node[i] = Math.hypot(u - Math.round(u), v - Math.round(v)) * cell;
      gap[i] = Math.hypot(u - Math.floor(u) - 0.5, v - Math.floor(v) - 0.5) * cell;
    }
  return { node, gap };
}

/**
 * Сколько туши в точке: 0 — бумага, 1 — тушь. tone — доля тона от white к black, node и gap — расстояния до узла и
 * просвета; край точки сглажен на одну точку кадра.
 * @param {number} tone
 * @param {number} node
 * @param {number} gap
 * @param {number} cell
 */
export function inked(tone, node, gap, cell) {
  if (tone <= 0) return 0;
  if (tone >= 1) return 1;
  if (tone <= 0.5) return clamp(cell * Math.sqrt(tone / Math.PI) - node + 0.5);
  return 1 - clamp(cell * Math.sqrt((1 - tone) / Math.PI) - gap + 0.5);
}

/**
 * Доля тона по яркости: темнее black — 1, светлее white — 0.
 * @param {number} light
 * @param {Pick<ComicLook, 'black' | 'white'>} look
 */
export function tone(light, look) {
  return clamp((look.white - light) / (look.white - look.black));
}

/**
 * Проход комикса.
 * @param {ComicLook} look
 * @param {Thing[]} things предметы сцены: к фигуркам тянутся хвосты пузырей
 */
export function makeComic(look, things) {
  const m = look.margin_px;
  const [pw, ph] = [W - 2 * m, H - 2 * m];
  const crop = cropTo(pw / ph); // какая часть кадра сцены идёт в панель
  const panel = makeCanvas(pw, ph);
  const pg = /** @type {CanvasRenderingContext2D} */ (panel.getContext('2d', { willReadFrequently: true }));
  const grid = screen(pw, ph, look.cell_px, look.angle);
  const [ink, paper] = [rgb(look.ink), rgb(look.paper)];
  const measure = measurer(TYPED);
  const captions = stackCaptions(look, measure, pw);
  const balloons = look.lines.filter((line) => line.speaker !== null).map((line) => layoutBalloon(line, look, measure, pw));
  /** @param {[number, number]} point кадра сцены */
  const toPanel = ([x, y]) => /** @type {[number, number]} */ ([m + ((x - crop.x) * pw) / crop.w, m + ((y - crop.y) * ph) / crop.h]);

  /**
   * @param {CanvasRenderingContext2D} g
   * @param {CanvasImageSource} source кадр сцены во весь кадр
   * @param {number} frame от начала плана
   * @param {(point: [number, number, number]) => [number, number]} project точка сцены — в точку кадра сцены
   */
  return (g, source, frame, project) => {
    pg.drawImage(source, crop.x, crop.y, crop.w, crop.h, 0, 0, pw, ph);
    const image = pg.getImageData(0, 0, pw, ph);
    const data = image.data;
    for (let i = 0, p = 0; i < grid.node.length; i++, p += 4) {
      const light = (LUMA[0] * data[p] + LUMA[1] * data[p + 1] + LUMA[2] * data[p + 2]) / 255;
      const k = inked(tone(light, look), grid.node[i], grid.gap[i], look.cell_px);
      data[p] = paper[0] + (ink[0] - paper[0]) * k;
      data[p + 1] = paper[1] + (ink[1] - paper[1]) * k;
      data[p + 2] = paper[2] + (ink[2] - paper[2]) * k;
      data[p + 3] = 255;
    }
    pg.putImageData(image, 0, 0);
    g.save();
    g.fillStyle = look.paper;
    g.fillRect(0, 0, W, H);
    g.drawImage(panel, m, m);
    g.lineWidth = look.border_px;
    g.strokeStyle = look.ink;
    g.strokeRect(m + look.border_px / 2, m + look.border_px / 2, pw - look.border_px, ph - look.border_px);
    for (const caption of captions) if (frame >= caption.start) drawCaption(g, caption, look);
    for (const balloon of balloons) {
      if (frame < balloon.line.start) continue;
      const thing = things.find((one) => one.id === balloon.line.speaker);
      if (!thing) throw new Error(`нет фигурки ${balloon.line.speaker}: к ней пузырь реплики ${balloon.line.role}`);
      const [x, z] = /** @type {[number, number]} */ (thing.at);
      const head = toPanel(project([x, /** @type {number} */ (thing.height) * look.head, z]));
      drawBalloon(g, balloon, head, look);
    }
    g.restore();
  };
}

/**
 * Часть кадра сцены с соотношением сторон панели, по середине.
 * @param {number} aspect ширина к высоте
 */
function cropTo(aspect) {
  const w = Math.min(W, H * aspect);
  const h = w / aspect;
  return { x: (W - w) / 2, y: (H - h) / 2, w, h };
}

/** @param {string} hex */
function rgb(hex) {
  const n = Number.parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/**
 * Подписи закадрового голоса: стопкой, низ последней — на look.bottom; каждая появляется со своим первым словом.
 * @param {ComicLook} look
 * @param {(text: string, size: number) => number} measure
 * @param {number} pw ширина панели
 */
function stackCaptions(look, measure, pw) {
  const width = pw * look.box;
  const placed = look.lines
    .filter((line) => line.speaker === null)
    .map((line) => ({ start: line.start, ...block(line.text, width, look, measure) }));
  let y = H * look.bottom - placed.reduce((sum, one) => sum + one.height, 0) - (placed.length - 1) * look.text_px * BOX.gap;
  return placed.map((one) => {
    const at = { ...one, x: look.margin_px + BOX.inset, y };
    y += one.height + look.text_px * BOX.gap;
    return at;
  });
}

/**
 * Текст в рамку шириной width: строки, кегль и высота.
 * @param {string} text
 * @param {number} width
 * @param {ComicLook} look
 * @param {(text: string, size: number) => number} measure
 */
function block(text, width, look, measure) {
  const pad = look.text_px * BOX.pad;
  const room = width - 2 * pad;
  const longest = text.split(/\s+/).reduce((a, b) => (measure(a, look.text_px) >= measure(b, look.text_px) ? a : b));
  const size = fit(longest, room, look.text_px, look.smallest, measure); // самое длинное слово влезает в строку
  const rows = wrap(text, room, (part) => measure(part, size));
  return { rows, size, width, height: rows.length * size * BOX.lead + 2 * pad };
}

/**
 * @param {CanvasRenderingContext2D} g
 * @param {ReturnType<typeof stackCaptions>[number]} caption
 * @param {ComicLook} look
 */
function drawCaption(g, caption, look) {
  g.fillStyle = look.paper;
  g.strokeStyle = look.ink;
  g.lineWidth = BOX.stroke;
  g.fillRect(caption.x, caption.y, caption.width, caption.height);
  g.strokeRect(caption.x, caption.y, caption.width, caption.height);
  writeRows(g, caption.rows, caption.size, caption.x + look.text_px * BOX.pad, caption.y + look.text_px * BOX.pad, 'left', look);
}

/**
 * Пузырь реплики: строки и размер овала; место над головой — по кадру.
 * @param {Spoken} line
 * @param {ComicLook} look
 * @param {(text: string, size: number) => number} measure
 * @param {number} pw
 */
function layoutBalloon(line, look, measure, pw) {
  const width = pw * look.box;
  const inner = block(line.text, width * (1 - 2 * BALLOON.pad), look, measure);
  return { line, ...inner, rx: width / 2, ry: Math.max(inner.height * BALLOON.aspect, width * BALLOON.low) / 2 };
}

/**
 * @param {CanvasRenderingContext2D} g
 * @param {ReturnType<typeof layoutBalloon>} balloon
 * @param {[number, number]} head
 * @param {ComicLook} look
 */
function drawBalloon(g, balloon, head, look) {
  const m = look.margin_px + look.border_px + BALLOON.gap;
  const cx = clamp(head[0], m + balloon.rx, W - m - balloon.rx);
  const cy = clamp(head[1] - H * BALLOON.lift - balloon.ry, m + balloon.ry, H - m - balloon.ry);
  const tip = [head[0], head[1] - BALLOON.gap];
  const root = balloon.rx * BALLOON.tail;
  g.fillStyle = '#ffffff';
  g.strokeStyle = look.ink;
  g.lineWidth = BALLOON.stroke;
  g.beginPath();
  g.moveTo(cx - root, cy + balloon.ry * 0.8);
  g.lineTo(tip[0], tip[1]);
  g.lineTo(cx + root, cy + balloon.ry * 0.8);
  g.closePath();
  g.fill();
  g.stroke();
  g.beginPath();
  g.ellipse(cx, cy, balloon.rx, balloon.ry, 0, 0, Math.PI * 2);
  g.fill();
  g.stroke();
  g.beginPath(); // хвост выходит из овала без его линии
  g.moveTo(cx - root * 0.8, cy + balloon.ry * 0.8);
  g.lineTo(cx + root * 0.8, cy + balloon.ry * 0.8);
  g.lineTo(tip[0], tip[1]);
  g.closePath();
  g.fill();
  writeRows(g, balloon.rows, balloon.size, cx, cy - balloon.height / 2 + look.text_px * BOX.pad, 'center', look);
}

/**
 * @param {CanvasRenderingContext2D} g
 * @param {string[]} rows
 * @param {number} size
 * @param {number} x
 * @param {number} top
 * @param {CanvasTextAlign} align
 * @param {ComicLook} look
 */
function writeRows(g, rows, size, x, top, align, look) {
  g.fillStyle = look.ink;
  g.font = `${size}px "${TYPED}"`;
  g.textAlign = align;
  g.textBaseline = 'top';
  rows.forEach((row, i) => g.fillText(row, x, top + i * size * BOX.lead));
}

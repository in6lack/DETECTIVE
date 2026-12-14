// Разрез улицы в сводке загадки (docs/ARCHIVE/TZ-sightlines.md): чертёж из самой сцены, точно сбоку и без перспективы, —
// сечения плоскостью поперёк улицы ровной серой заливкой с контуром тушью, предметы за разрезом контуром, фигурки
// силуэтами, как в сцене; линии взгляда растут от глаз свидетелей по очереди и кончаются поперечным штрихом на
// преграде или точкой на цели. Где линия обрывается, посчитал Python по предметам сцены (sight в scenery.py).
import { SVGLoader } from 'three/addons/loaders/SVGLoader.js';
import { tone } from '../colour.js';
import { passed } from '../kit.js';

/** @import { Eye, Section, SectionSight, Summary } from '../types.js' */
/** @typedef {[number, number, number, number]} Rect слева, сверху, справа, снизу — точки кадра */
/** @typedef {{ colour: string, rings: [number, number][][] }[]} Shape силуэт: заливки по порядку, контуры с дырами */

const DOT = 2; // точка у глаз и на цели дошедшей линии: радиус к толщине линии

/**
 * Где разрез на кадре: окно чертежа одним масштабом посередине места room. Глаз разреза — точка сцены в точку кадра
 * без перспективы: x сцены не важен, z идёт вправо, если камера смотрит к +x, и влево, если к −x; расстояние —
 * всегда перед камерой.
 * @param {Section} section
 * @param {Rect} room
 * @returns {{ eye: Eye, box: Rect, scale: number }}
 */
export function fitSection(section, room) {
  const [[z0, z1], [y0, y1]] = [section.frame.z, section.frame.y];
  const scale = Math.min((room[2] - room[0]) / (z1 - z0), (room[3] - room[1]) / (y1 - y0));
  const [width, height] = [(z1 - z0) * scale, (y1 - y0) * scale];
  const [left, top] = [(room[0] + room[2] - width) / 2, (room[1] + room[3] - height) / 2];
  /** @type {Eye} */
  const eye = ([, y, z]) => [left + (section.facing > 0 ? z - z0 : z1 - z) * scale, top + (y1 - y) * scale, 1];
  return { eye, box: [left, top, left + width, top + height], scale };
}

/**
 * Место разреза: безопасная часть кадра на панели, ниже надписи рубрики и выше слов плана, с полем gap от них.
 * Места нет — ошибка.
 * @param {Rect} room безопасная часть кадра
 * @param {Rect} area панель комикса
 * @param {Rect | null} above надпись рубрики
 * @param {Rect[]} below слова плана
 * @param {number} gap
 * @returns {Rect}
 */
export function sectionRoom(room, area, above, below, gap) {
  const top = Math.max(room[1], area[1], above ? above[3] + gap : -Infinity);
  const bottom = Math.min(room[3], area[3], ...below.map((box) => box[1] - gap));
  const [left, right] = [Math.max(room[0], area[0]), Math.min(room[2], area[2])];
  if (bottom <= top || right <= left) throw new Error('разрезу сводки нет места между надписью рубрики и словами');
  return [left, top, right, bottom];
}

/**
 * Линия взгляда на кадре: от глаз к концу — на преграде или в цели — и какая её доля уже проведена.
 * @param {SectionSight} line
 * @param {Eye} eye
 * @param {number} frame
 */
export function sightAt(line, eye, frame) {
  const [ax, ay] = eye(line.eye);
  const [bx, by] = eye(line.to);
  /** @type {[number, number]} */
  const from = [ax, ay];
  /** @type {[number, number]} */
  const to = [bx, by];
  return { from, to, k: passed(frame, line.start, line.end) };
}

/**
 * Поперечный штрих обрыва: длиной stop_px поперёк линии, серединой в её конце.
 * @param {[number, number]} from
 * @param {[number, number]} to
 * @param {number} length
 * @returns {[[number, number], [number, number]]}
 */
export function stopTick(from, to, length) {
  const [dx, dy] = [to[0] - from[0], to[1] - from[1]];
  const size = Math.hypot(dx, dy) || 1;
  const [nx, ny] = [(-dy / size) * (length / 2), (dx / size) * (length / 2)];
  return [
    [to[0] + nx, to[1] + ny],
    [to[0] - nx, to[1] - ny],
  ];
}

/**
 * Знаки разреза, на которые подпись не наезжает: линии взгляда целиком — отрезками с полутолщиной, — штрихи обрыва
 * и точки на концах.
 * @param {Summary} summary
 * @param {Eye} eye
 * @returns {{ what: string, from: [number, number], to: [number, number], half: number }[]}
 */
export function sightMarks(summary, eye) {
  const { section, sight_px: width, stop_px: tick } = summary;
  if (!section || width === undefined || tick === undefined) return [];
  const half = width / 2;
  const dot = width * DOT;
  return section.sights.flatMap((line) => {
    const { from, to } = sightAt(line, eye, line.end);
    const what = `линию взгляда ${line.who}`;
    const [a, b] = stopTick(from, to, tick);
    const end = line.stop ? { what: `обрыв линии взгляда ${line.who}`, from: a, to: b, half } : { what: `конец линии взгляда ${line.who}`, from: to, to, half: dot };
    return [{ what, from, to, half }, { what: `начало линии взгляда ${line.who}`, from, to: from, half: dot }, end];
  });
}

/**
 * Силуэт фигурки из её SVG — те же заливки и порядок, что у фигурки в сцене (kinds/figure.js), — и его охват.
 * @param {string} svg
 */
export function silhouette(svg) {
  const loaded = new SVGLoader().parse(svg);
  /** @type {Shape} */
  const shape = [];
  for (const path of loaded.paths) {
    const style = /** @type {{ fill?: string } | undefined} */ (path.userData?.style);
    if (style?.fill === 'none') continue; // штрих, а не заливка: у фигурки сцены его тоже нет
    for (const part of SVGLoader.createShapes(path)) {
      const rings = [part.getPoints(), ...part.holes.map((hole) => hole.getPoints())];
      shape.push({ colour: `#${path.color.getHexString()}`, rings: rings.map((ring) => ring.map((p) => /** @type {[number, number]} */ ([p.x, p.y]))) });
    }
  }
  const points = shape.flatMap((fill) => fill.rings.flat());
  const [xs, ys] = [points.map((p) => p[0]), points.map((p) => p[1])];
  return { shape, bounds: /** @type {Rect} */ ([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]) };
}

/**
 * Разрез: сечения, предметы за разрезом, силуэты фигурок и линии взгляда, проведённые к кадру frame; всё — в окне
 * чертежа. k — насколько проступил разрез.
 * @param {CanvasRenderingContext2D} g
 * @param {Summary} summary
 * @param {{ eye: Eye, box: Rect, scale: number }} fit
 * @param {Map<string, ReturnType<typeof silhouette>>} shapes силуэты фигурок по id
 * @param {number} k
 * @param {number} frame
 */
export function drawSection(g, summary, fit, shapes, k, frame) {
  const section = summary.section;
  if (!section || k <= 0) return;
  const { eye, box } = fit;
  /** @param {[number, number, number, number]} part z0, y0, z1, y1 */
  const rect = ([z0, y0, z1, y1]) => {
    const [ax, ay] = eye([0, y0, z0]);
    const [bx, by] = eye([0, y1, z1]);
    return /** @type {[number, number, number, number]} */ ([Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay)]);
  };
  g.save();
  g.globalAlpha = k;
  g.beginPath();
  g.rect(box[0], box[1], box[2] - box[0], box[3] - box[1]);
  g.clip();
  g.lineJoin = 'miter';
  g.strokeStyle = summary.ink;
  g.lineWidth = 2 * summary.line_px; // контур вдвое толще, а заливка поверх оставляет его внешнюю половину: швов между частями нет
  for (const part of section.cuts) g.strokeRect(...rect(part));
  g.fillStyle = tone(summary.ink, summary.paper, summary.grey ?? 0);
  for (const part of section.cuts) g.fillRect(...rect(part));
  g.lineWidth = summary.line_px;
  for (const part of section.beyond) g.strokeRect(...rect(part));
  for (const figure of section.figures) {
    const made = shapes.get(figure.id);
    if (!made) throw new Error(`разрез: нет силуэта фигурки ${figure.id}`);
    const [x, bottom] = eye([0, figure.base, figure.z]);
    const [left, top, right, low] = made.bounds;
    const size = (figure.height * fit.scale) / (low - top);
    for (const fill of made.shape) {
      g.fillStyle = fill.colour;
      g.beginPath();
      for (const ring of fill.rings) {
        ring.forEach(([px, py], i) => {
          const at = /** @type {[number, number]} */ ([x + (px - (left + right) / 2) * size, bottom - (low - py) * size]);
          if (i === 0) g.moveTo(...at);
          else g.lineTo(...at);
        });
        g.closePath();
      }
      g.fill('evenodd');
    }
  }
  drawSights(g, summary, eye, frame);
  g.restore();
}

/**
 * Линии взгляда к кадру frame: растёт от глаз, у глаз точка; готовая кончается штрихом обрыва или точкой на цели.
 * @param {CanvasRenderingContext2D} g
 * @param {Summary} summary
 * @param {Eye} eye
 * @param {number} frame
 */
function drawSights(g, summary, eye, frame) {
  const { section, sight_px: width, stop_px: tick } = summary;
  if (!section || width === undefined || tick === undefined) return;
  g.strokeStyle = g.fillStyle = summary.ink;
  g.lineWidth = width;
  g.lineCap = 'round';
  const dot = width * DOT;
  for (const line of section.sights) {
    const { from, to, k } = sightAt(line, eye, frame);
    if (k <= 0) continue;
    const at = /** @type {[number, number]} */ ([from[0] + (to[0] - from[0]) * k, from[1] + (to[1] - from[1]) * k]);
    g.beginPath();
    g.arc(from[0], from[1], dot, 0, Math.PI * 2);
    g.fill();
    g.beginPath();
    g.moveTo(...from);
    g.lineTo(...at);
    g.stroke();
    if (k < 1) continue;
    g.beginPath();
    if (line.stop) {
      const [a, b] = stopTick(from, to, tick);
      g.moveTo(...a);
      g.lineTo(...b);
      g.stroke();
    } else {
      g.arc(to[0], to[1], dot, 0, Math.PI * 2);
      g.fill();
    }
  }
}

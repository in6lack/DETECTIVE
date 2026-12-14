// Вид комикса на холсте страницы (docs/TZ/shorts.md, «Вид загадки: комикс»): кадр сцены — в панель на весь
// кадр с полями бумаги и рамкой, нарисованный тушью: контур там, где кончается предмет или ломается грань, и плоские
// пятна тона — темнее black сплошная тушь, светлее white чистая бумага, между ними ровная серая заливка grey. По
// сплошной туши контур идёт бумагой: чёрное на чёрном иначе не видно. Красное, которое сцене можно (галстук Лазара), —
// красным канала поверх пятен, в своём контуре.
// Слова под планом — на панели: закадровый голос — в подписях внизу, реплика фигурки — в пузыре с хвостом к её голове.
// В сводке пятна бледнеют до бумаги, а рёбра остаются тушью (makeInker, fade).
import { H, RED, TYPED, W, clamp, fit, makeCanvas, measurer } from '../kit.js';
import { wrap } from '../views/card.js';

/** @import { ComicLook, Passes, Spoken, Thing } from '../types.js' */

// Подпись: поля, промежуток между подписями и интерлиньяж — доли кегля; рамка и отступ от края панели — точки
const BOX = { pad: 0.5, gap: 0.45, lead: 1.2, stroke: 4, inset: 26 };
// Пузырь: поля — доля ширины, высота овала — к высоте строк и не ниже low ширины; подъём над головой — доля высоты кадра
const BALLOON = { pad: 0.16, aspect: 1.25, low: 0.2, stroke: 5, lift: 0.07, tail: 0.18, gap: 14 };
const MITER = 10; // предел острого угла штриха у холста (miterLimit по умолчанию): дальше угол срезается
const LUMA = [0.2126, 0.7152, 0.0722];
const HALF = 127.5; // ноль нормали в байте
const EDGE_SOFT = 1; // край линии и пятна сглажен квадратом такого радиуса, точек: без лесенки
// Особые предметы в проходе предметов (stage.js) — RGBA одним числом, как в ImageData
export const FLAKE = 0xffffffff; // хлопок снега — белый: он бумага поверх туши
export const KEPT = 0xff0000ff; // красная часть силуэта — чистый красный: она остаётся красной

/**
 * Размыть поле квадратом радиуса r: по строкам, затем по столбцам; за краем — крайняя точка.
 * @param {Float32Array} field
 * @param {number} width
 * @param {number} height
 * @param {number} r
 * @param {Float32Array} spare буфер того же размера
 */
export function blur(field, width, height, r, spare) {
  if (r <= 0) return;
  const n = 2 * r + 1;
  for (let y = 0; y < height; y++) {
    const row = y * width;
    let sum = 0;
    for (let x = -r; x <= r; x++) sum += field[row + clamp(x, 0, width - 1)];
    for (let x = 0; x < width; x++) {
      spare[row + x] = sum / n;
      sum += field[row + Math.min(width - 1, x + r + 1)] - field[row + Math.max(0, x - r)];
    }
  }
  for (let x = 0; x < width; x++) {
    let sum = 0;
    for (let y = -r; y <= r; y++) sum += spare[clamp(y, 0, height - 1) * width + x];
    for (let y = 0; y < height; y++) {
      field[y * width + x] = sum / n;
      sum += spare[Math.min(height - 1, y + r + 1) * width + x] - spare[Math.max(0, y - r) * width + x];
    }
  }
}

/**
 * Контур: тушь в точке, если по обе стороны от неё — за line_px/2 точек влево и вправо или вверх и вниз — другой
 * предмет или грань, повёрнутая больше чем на crease градусов. Линия ложится по середине перемены толщиной line_px;
 * хлопья снега контура не дают. 1 — тушь.
 * @param {Uint32Array} ids предмет каждой точки — плоским цветом
 * @param {Uint8ClampedArray} faces нормаль каждой точки, RGBA: (n + 1) / 2 единичной нормали
 * @param {number} width
 * @param {number} height
 * @param {Pick<ComicLook, 'line_px' | 'crease'>} look
 * @param {Float32Array} into
 */
export function contour(ids, faces, width, height, look, into) {
  into.fill(0);
  const [back, ahead] = [Math.floor(look.line_px / 2), Math.ceil(look.line_px / 2)];
  const cos = Math.cos((look.crease * Math.PI) / 180) * HALF * HALF; // нормали в байтах — длины HALF
  const same = new Uint32Array(faces.buffer, faces.byteOffset, width * height); // нормаль точки одним числом
  /** @param {number} a @param {number} b */
  const broken = (a, b) => {
    if (ids[a] !== ids[b] && ids[a] !== FLAKE && ids[b] !== FLAKE) return true;
    if (same[a] === same[b]) return false;
    const [p, q] = [4 * a, 4 * b];
    return (faces[p] - HALF) * (faces[q] - HALF) + (faces[p + 1] - HALF) * (faces[q + 1] - HALF) + (faces[p + 2] - HALF) * (faces[q + 2] - HALF) < cos;
  };
  for (let y = back; y < height - ahead; y++)
    for (let x = back; x < width - ahead; x++) {
      const i = y * width + x;
      if (broken(i - back, i + ahead) || broken(i - back * width, i + ahead * width)) into[i] = 1;
    }
}

/**
 * Пятна тона по яркости light (0–1, уже смягчённой): доля туши — 1 темнее black, 0 светлее white, grey между ними.
 * @param {Float32Array} light
 * @param {Pick<ComicLook, 'black' | 'white' | 'grey'>} look
 * @param {Float32Array} into
 */
export function spots(light, look, into) {
  for (let i = 0; i < light.length; i++) {
    const l = light[i];
    into[i] = l < look.black ? 1 : l > look.white ? 0 : look.grey;
  }
}

/**
 * Кадр сцены в тушь: доля туши и доля красного каждой точки во весь кадр. Контур по сплошной туши — бумагой. Бумага
 * сводки fade (0–1) бледнит пятна до бумаги, а контур по ним из бумаги становится тушью: рёбра остаются.
 * @param {Pick<ComicLook, 'line_px' | 'crease' | 'soften_px' | 'black' | 'white' | 'grey'>} look
 * @param {number} width
 * @param {number} height
 */
export function makeInker(look, width, height) {
  const size = width * height;
  const [light, ink, line, red, spare] = [0, 0, 0, 0, 0].map(() => new Float32Array(size));
  /**
   * @param {Uint8ClampedArray} lit кадр со светом, RGBA
   * @param {Uint32Array} ids
   * @param {Uint8ClampedArray} faces нормали, RGBA
   * @param {number} [fade] бумага сводки: 0 — комикс как есть, 1 — одни рёбра тушью по бумаге
   */
  return (lit, ids, faces, fade = 0) => {
    for (let i = 0, p = 0; i < size; i++, p += 4) light[i] = (LUMA[0] * lit[p] + LUMA[1] * lit[p + 1] + LUMA[2] * lit[p + 2]) / 255;
    blur(light, width, height, look.soften_px, spare); // границы пятен — плавной кривой, а не по дрожи света
    spots(light, look, ink);
    contour(ids, faces, width, height, look, line);
    let reds = false;
    for (let i = 0; i < size; i++) {
      const kept = ids[i] === KEPT;
      const under = kept ? 0 : ink[i]; // под красным — бумага: красное ложится на неё
      const stroke = under === 1 ? 0 : 1; // по сплошной туши — бумагой
      const pale = under * (1 - fade);
      const edge = stroke + (1 - stroke) * fade;
      ink[i] = pale + (edge - pale) * line[i];
      red[i] = kept ? 1 - line[i] : 0;
      reds ||= kept;
    }
    blur(ink, width, height, EDGE_SOFT, spare);
    if (reds) blur(red, width, height, EDGE_SOFT, spare); // красное в кадре редко: без него поле красного — нули
    for (let i = 0; i < size; i++) if (ids[i] === FLAKE) ink[i] = red[i] = 0;
    return { ink, red };
  };
}

/**
 * Проход комикса: рисунок панели (art) и слова поверх него (words) — между ними ложится то, что слова не закрывают
 * (обводка); toPanel — где точка кадра сцены на панели; boxes — где на кадре слова, что уже звучат: их проверяют на
 * зоны Shorts; inner — панель внутри рамки: схема сводки не выходит за неё. art с fade — бумага сводки; blank — пустая
 * панель для разреза сводки.
 * @param {ComicLook} look
 * @param {Thing[]} things предметы сцены: к фигуркам тянутся хвосты пузырей
 */
export function makeComic(look, things) {
  const m = look.margin_px;
  const [pw, ph] = [W - 2 * m, H - 2 * m];
  const crop = cropTo(pw / ph); // какая часть кадра сцены идёт в панель
  const measure = measurer(TYPED);
  const captions = stackCaptions(look, measure, pw);
  const balloons = look.lines.filter((line) => line.speaker !== null).map((line) => layoutBalloon(line, look, measure, pw));
  /** @param {[number, number]} point кадра сцены */
  const toPanel = ([x, y]) => /** @type {[number, number]} */ ([m + ((x - crop.x) * pw) / crop.w, m + ((y - crop.y) * ph) / crop.h]);

  const ink = makeInked(look, look.ink, look.paper);
  /**
   * Панель: кадр сцены тушью, поля бумаги и рамка.
   * @param {CanvasRenderingContext2D} g
   * @param {Passes} passes проходы кадра сцены во весь кадр
   * @param {number} [fade] бумага сводки
   */
  const art = (g, passes, fade = 0) => {
    const full = ink(passes, fade);
    g.save();
    g.fillStyle = look.paper;
    g.fillRect(0, 0, W, H);
    g.drawImage(full, crop.x, crop.y, crop.w, crop.h, m, m, pw, ph);
    frame(g);
    g.restore();
  };
  /**
   * Пустая панель — бумага и рамка: на разрезе сводки, когда улица ушла (docs/ARCHIVE/TZ-sightlines.md).
   * @param {CanvasRenderingContext2D} g
   */
  const blank = (g) => {
    g.save();
    g.fillStyle = look.paper;
    g.fillRect(0, 0, W, H);
    frame(g);
    g.restore();
  };
  /** @param {CanvasRenderingContext2D} g — рамка панели тушью */
  const frame = (g) => {
    g.lineWidth = look.border_px;
    g.strokeStyle = look.ink;
    g.strokeRect(m + look.border_px / 2, m + look.border_px / 2, pw - look.border_px, ph - look.border_px);
  };
  /**
   * Где пузырь на кадре: над головой его фигурки.
   * @param {ReturnType<typeof layoutBalloon>} balloon
   * @param {(point: [number, number, number]) => [number, number]} project точка сцены — в точку кадра сцены
   */
  const placed = (balloon, project) => {
    const thing = things.find((one) => one.id === balloon.line.speaker);
    if (!thing) throw new Error(`нет фигурки ${balloon.line.speaker}: к ней пузырь реплики ${balloon.line.role}`);
    const [x, z] = /** @type {[number, number]} */ (thing.at);
    const head = /** @type {number} */ (thing.base ?? 0) + /** @type {number} */ (thing.height) * look.head; // от низа силуэта
    return placeBalloon(balloon, toPanel(project([x, head, z])), look);
  };
  /**
   * Слова, что уже звучат: подписи и пузыри.
   * @param {CanvasRenderingContext2D} g
   * @param {number} frame от начала плана
   * @param {(point: [number, number, number]) => [number, number]} project точка сцены — в точку кадра сцены
   */
  const words = (g, frame, project) => {
    g.save();
    for (const caption of captions) if (frame >= caption.start) drawCaption(g, caption, look);
    for (const balloon of balloons) if (frame >= balloon.line.start) drawBalloon(g, balloon, placed(balloon, project), look);
    g.restore();
  };
  /**
   * Где на кадре слова, что уже звучат: рамка подписи и пузырь со штрихом — овал и хвост до острия.
   * @param {number} frame
   * @param {(point: [number, number, number]) => [number, number]} project
   * @returns {{ what: string, box: [number, number, number, number] }[]}
   */
  const boxes = (frame, project) => [
    ...captions
      .filter((caption) => frame >= caption.start)
      .map((c) => ({ what: `подпись «${c.text}»`, box: grow([c.x, c.y, c.x + c.width, c.y + c.height], BOX.stroke / 2) })),
    ...balloons
      .filter((balloon) => frame >= balloon.line.start)
      .map((b) => {
        const { cx, cy, tip } = placed(b, project);
        const oval = grow([cx - b.rx, cy - b.ry, cx + b.rx, cy + b.ry], BALLOON.stroke / 2);
        const [x, y] = tip;
        const end = grow([x, y, x, y], (MITER * BALLOON.stroke) / 2); // острие хвоста со штрихом: угол — до предела среза
        const box = /** @type {[number, number, number, number]} */ ([
          Math.min(oval[0], end[0]), Math.min(oval[1], end[1]), Math.max(oval[2], end[2]), Math.max(oval[3], end[3]),
        ]);
        return { what: `пузырь ${b.line.role} «${b.line.text}»`, box };
      }),
  ];
  const edge = m + look.border_px;
  const inner = /** @type {[number, number, number, number]} */ ([edge, edge, W - edge, H - edge]); // панель без рамки
  return { art, blank, words, toPanel, boxes, inner };
}

/**
 * Кадр сцены тушью во весь кадр, на своём холсте: доля туши — от бумаги paper к туши ink, красное — красным канала.
 * @param {Pick<ComicLook, 'line_px' | 'crease' | 'soften_px' | 'black' | 'white' | 'grey'>} look
 * @param {string} inkColour
 * @param {string} paperColour
 */
function makeInked(look, inkColour, paperColour) {
  const full = makeCanvas(W, H);
  const fg = /** @type {CanvasRenderingContext2D} */ (full.getContext('2d'));
  const inker = makeInker(look, W, H);
  const out = fg.createImageData(W, H);
  const pixels = new Uint32Array(out.data.buffer);
  const tones = palette(rgb(inkColour), rgb(paperColour));
  const toneBytes = new Uint8Array(tones.buffer);
  const red = rgb(RED);
  const bytes = out.data;
  /**
   * @param {Passes} passes проходы кадра сцены во весь кадр
   * @param {number} fade бумага сводки
   */
  return (passes, fade) => {
    const share = inker(passes.lit, passes.ids, passes.normals, fade);
    for (let y = 0; y < H; y++) {
      const [to, from] = [y * W, (H - 1 - y) * W]; // проходы — снизу вверх
      for (let x = 0; x < W; x++) {
        const k = (share.ink[from + x] * 255 + 0.5) | 0;
        const r = share.red[from + x];
        if (r === 0) pixels[to + x] = tones[k];
        else {
          for (let c = 0; c < 3; c++) bytes[4 * (to + x) + c] = toneBytes[4 * k + c] + (red[c] - toneBytes[4 * k + c]) * r;
          bytes[4 * (to + x) + 3] = 255;
        }
      }
    }
    fg.putImageData(out, 0, 0);
    return full;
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

/**
 * Цвет точки по доле туши k/255 — RGBA одним числом, как в ImageData.
 * @param {number[]} ink
 * @param {number[]} paper
 */
function palette(ink, paper) {
  const tones = new Uint32Array(256);
  const bytes = new Uint8ClampedArray(tones.buffer);
  for (let k = 0; k < 256; k++)
    for (let c = 0; c < 3; c++) {
      bytes[4 * k + c] = paper[c] + ((ink[c] - paper[c]) * k) / 255;
      bytes[4 * k + 3] = 255;
    }
  return tones;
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
    .map((line) => ({ start: line.start, text: line.text, ...block(line.text, width, look, measure) }));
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
 * Прямоугольник, раздвинутый на by во все стороны.
 * @param {[number, number, number, number]} box
 * @param {number} by
 * @returns {[number, number, number, number]}
 */
function grow([left, top, right, bottom], by) {
  return [left - by, top - by, right + by, bottom + by];
}

/**
 * Место пузыря: над головой head, но внутри панели; хвост — к голове.
 * @param {ReturnType<typeof layoutBalloon>} balloon
 * @param {[number, number]} head
 * @param {ComicLook} look
 */
function placeBalloon(balloon, head, look) {
  const m = look.margin_px + look.border_px + BALLOON.gap;
  const cx = clamp(head[0], m + balloon.rx, W - m - balloon.rx);
  const cy = clamp(head[1] - H * BALLOON.lift - balloon.ry, m + balloon.ry, H - m - balloon.ry);
  return { cx, cy, tip: /** @type {[number, number]} */ ([head[0], head[1] - BALLOON.gap]) };
}

/**
 * @param {CanvasRenderingContext2D} g
 * @param {ReturnType<typeof layoutBalloon>} balloon
 * @param {ReturnType<typeof placeBalloon>} at
 * @param {ComicLook} look
 */
function drawBalloon(g, balloon, { cx, cy, tip }, look) {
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

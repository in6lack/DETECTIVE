// Лист Киры: строки описи слева, карточки людей по кругу около жертвы, прозвища из книги внизу, красные нити.
// Где что лежит, задают места из задания, поэтому от плана к плану вещь не сдвигается.
import { aim, look } from '../camera.js';
import { loadDrawing } from '../drawing.js';
import { DISPLAY, HAND, INK, W, clamp, easeOut, fit, lerp, makeCanvas, passed, random, smooth } from '../kit.js';
import { handwriting, loadPaper, oldFilm, paper, pencilCircle, pencilLine } from '../paper.js';

/** @import { Draw, Event, SheetCard, SheetLine, SheetNickname, SheetView } from '../types.js' */
/** @import { Box } from '../camera.js' */
/** @import { Measure } from '../kit.js' */

export const LINES = { x: 80, top: 130, bottom: 1010, width: 860, size: 44, step: 80 };
export const RING = { x: 1445, y: 440, rx: 333, ry: 295, most: 6 }; // середина и полуоси круга карточек
export const CARD = { width: 276, height: 230, photo: 150, pad: 12, size: 40 };
export const TAGS = { y: 962, left: 1000, right: 1900, width: 200, height: 160, size: 44, photo: 104 };
const CLOCK = { x: W / 2, y: 112, r: 78, size: 72, fade: 8, digits: 'rgba(23,18,13,0.4)' };
const FACE = { card: '#eee5d0', back: '#ddd0b4', edge: 'rgba(60,45,30,0.45)', shadow: 'rgba(40,28,15,0.35)' };
const TILT = 0.06; // карточки лежат чуть вкривь
const DROP = 0.9; // на сколько радиан опадает порванная нить
const RING_ROOM = { x: 40, y: 40 }; // поля вокруг круга карточек, когда он крупно
const LINE_ROOM = { x: 20, y: 0.3 }; // поля строки: по бокам в точках, сверху и снизу — в долях кегля
const X_HEIGHT = 0.3; // середина строчных букв выше линии строки на долю кегля

/**
 * @param {SheetView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  await loadPaper();
  if (view.slots.ring > RING.most) throw new Error(`по кругу помещается ${RING.most} карточек, а их ${view.slots.ring}`);
  const measure = measurer();
  /** @type {Map<string, HTMLCanvasElement>} */
  const faces = new Map();
  for (const card of view.cards) faces.set(card.name, await cardFace(card, measure, view.smallest));
  /** @type {Map<string, { back: HTMLCanvasElement, front: HTMLCanvasElement | null }>} */
  const tags = new Map();
  for (const tag of view.nicknames) tags.set(tag.name, await tagFaces(tag, measure, view.smallest));
  const lines = [...view.lines, ...view.notes].map((line) => ({
    ...line,
    y: rows(view.slots.rows)[line.row],
    size: fit(line.text, LINES.width, LINES.size, view.smallest, measure),
  }));
  const boxes = places(view, lines, measure);
  const camera = view.close === null ? null : boxes.get(view.close) ?? null;
  if (view.close !== null && camera === null) throw new Error(`крупно ${view.close} — этого на листе нет`);

  return (g, frame) => {
    paper(g);
    g.save();
    look(g, aim(camera, frame, view.length));
    threads(g, view, frame);
    for (const card of view.cards) {
      const k = appeared(view.events, 'pin', card.name, frame);
      laid(g, /** @type {HTMLCanvasElement} */ (faces.get(card.name)), ringAt(card.slot, view.slots.ring), k, card.slot);
    }
    for (const tag of view.nicknames) {
      const k = appeared(view.events, 'pin', tag.name, frame);
      const faces = /** @type {{ back: HTMLCanvasElement, front: HTMLCanvasElement | null }} */ (tags.get(tag.name));
      turning(g, faces, [tagAt(tag.slot, view.slots.tags), TAGS.y], k, turned(view, tag.name, frame), tag.slot);
    }
    for (const line of lines) handwriting(g, line.text, LINES.x, line.y, line.size, written(view.events, line.name, frame));
    view.events.forEach((event, i) => {
      const box = event.kind === 'circle' ? boxes.get(String(event.value)) : undefined;
      if (box) pencilCircle(g, ellipse(box), smooth(passed(frame, event.start, event.end)), 31 + i);
    });
    g.restore();
    clock(g, view.events, frame, fps);
    oldFilm(g, frame, fps);
  };
}

/** Мерило надписей рукой Киры. @returns {Measure} */
function measurer() {
  const g = /** @type {CanvasRenderingContext2D} */ (makeCanvas(1, 1).getContext('2d'));
  return (text, size) => {
    g.font = `${size}px "${HAND}"`;
    return g.measureText(text).width;
  };
}

/**
 * Линии строк столбца: сверху вниз, а когда их много — теснее.
 * @param {number} count
 */
export function rows(count) {
  const step = count > 1 ? Math.min(LINES.step, (LINES.bottom - LINES.top) / (count - 1)) : 0;
  return Array.from({ length: count }, (_, i) => LINES.top + i * step);
}

/**
 * Середина карточки: −1 — в середине круга, остальные — по кругу от верха по часовой стрелке.
 * @param {number} slot
 * @param {number} count
 * @returns {[number, number]}
 */
export function ringAt(slot, count) {
  if (slot < 0) return [RING.x, RING.y];
  const angle = -Math.PI / 2 + (2 * Math.PI * slot) / count;
  return [RING.x + RING.rx * Math.cos(angle), RING.y + RING.ry * Math.sin(angle)];
}

/**
 * Середина прозвища в нижнем ряду.
 * @param {number} slot
 * @param {number} count
 */
export function tagAt(slot, count) {
  const room = (TAGS.right - TAGS.left) / count;
  return TAGS.left + room * (slot + 0.5);
}

/**
 * Где что лежит: по имени — карточки, прозвища, строки и целые части листа.
 * @param {SheetView} view
 * @param {(SheetLine & { y: number, size: number })[]} lines
 * @param {Measure} measure
 */
function places(view, lines, measure) {
  /** @type {Map<string, Box>} */
  const boxes = new Map();
  const around = (/** @type {number} */ x, /** @type {number} */ y, /** @type {number} */ w, /** @type {number} */ h) => ({
    x: x - w / 2,
    y: y - h / 2,
    width: w,
    height: h,
  });
  for (const card of view.cards) boxes.set(card.name, around(...ringAt(card.slot, view.slots.ring), CARD.width, CARD.height));
  for (const tag of view.nicknames) boxes.set(tag.name, around(tagAt(tag.slot, view.slots.tags), TAGS.y, TAGS.width, TAGS.height));
  for (const line of lines) {
    const width = measure(line.text, line.size) + 2 * LINE_ROOM.x;
    const height = line.size * (1 + 2 * LINE_ROOM.y);
    boxes.set(line.name, { x: LINES.x - LINE_ROOM.x, y: line.y - line.size * X_HEIGHT - height / 2, width, height });
  }
  const top = rows(view.slots.rows);
  boxes.set('lines', { x: LINES.x - LINE_ROOM.x, y: LINES.top - LINES.size * 1.4, width: LINES.width + 2 * LINE_ROOM.x, height: (top.at(-1) ?? LINES.top) - LINES.top + LINES.size * 2.4 });
  const ring = Array.from({ length: view.slots.ring }, (_, slot) => ringAt(slot, view.slots.ring));
  const xs = ring.map(([x]) => x);
  const ys = ring.map(([, y]) => y);
  boxes.set('cards', {
    x: Math.min(...xs, RING.x) - CARD.width / 2 - RING_ROOM.x,
    y: Math.min(...ys, RING.y) - CARD.height / 2 - RING_ROOM.y,
    width: Math.max(...xs, RING.x) - Math.min(...xs, RING.x) + CARD.width + 2 * RING_ROOM.x,
    height: Math.max(...ys, RING.y) - Math.min(...ys, RING.y) + CARD.height + 2 * RING_ROOM.y,
  });
  boxes.set('nicknames', around((TAGS.left + TAGS.right) / 2, TAGS.y, TAGS.right - TAGS.left, TAGS.height + RING_ROOM.y));
  return boxes;
}

/** Овал вокруг того, что обводят. @param {Box} box @returns {[number, number, number, number]} */
function ellipse(box) {
  return [box.x + box.width / 2, box.y + box.height / 2, box.width * 0.54, box.height * 0.62];
}

/**
 * Сколько вещь уже легла: 1 — лежит с начала плана, иначе по своему событию.
 * @param {Event[]} events
 * @param {Event['kind']} kind
 * @param {string} name
 * @param {number} frame
 */
function appeared(events, kind, name, frame) {
  const event = events.find((e) => e.kind === kind && e.value === name);
  return event ? passed(frame, event.start, event.end) : 1;
}

/**
 * Сколько строки написано: 1 — была на листе с начала плана.
 * @param {Event[]} events
 * @param {string} name «line 3» или имя заметки
 * @param {number} frame
 */
function written(events, name, frame) {
  const event = events.find((e) => (e.kind === 'write' && `line ${e.value}` === name) || (e.kind === 'note' && e.value === name));
  return event ? passed(frame, event.start, event.end) : 1;
}

/**
 * Насколько прозвище перевёрнуто: 0 — рубашкой вверх, 1 — лицом.
 * @param {SheetView} view
 * @param {string} name
 * @param {number} frame
 */
function turned(view, name, frame) {
  if (view.turned.includes(name)) return 1;
  const event = view.events.find((e) => e.kind === 'turn' && e.value === name);
  return event ? passed(frame, event.start, event.end) : 0;
}

/**
 * Нити от середины к карточкам: натянутые, те, что тянут, и порванные, пока опадают.
 * @param {CanvasRenderingContext2D} g
 * @param {SheetView} view
 * @param {number} frame
 */
function threads(g, view, frame) {
  const centre = view.cards.find((card) => card.slot < 0);
  if (!centre) return;
  const from = ringAt(-1, view.slots.ring);
  for (const card of view.cards) {
    if (card.slot < 0) continue;
    const to = ringAt(card.slot, view.slots.ring);
    const pull = view.events.find((e) => e.kind === 'thread' && e.value === card.name);
    const drawn = view.threads.includes(card.name) ? 1 : pull ? passed(frame, pull.start, pull.end) : 0;
    const snap = view.events.find((e) => e.kind === 'snap' && e.value === card.name);
    const broken = snap ? passed(frame, snap.start, snap.end) : 0;
    if (drawn <= 0 || broken >= 1) continue;
    if (broken <= 0) {
      pencilLine(g, from, to, drawn, 7 + card.slot);
      continue;
    }
    const middle = /** @type {[number, number]} */ ([(from[0] + to[0]) / 2, (from[1] + to[1]) / 2]);
    g.save();
    g.globalAlpha = 1 - smooth(broken);
    for (const [anchor, end] of [[from, middle], [to, middle]]) pencilLine(g, anchor, fall(anchor, end, easeOut(broken)), 1, 7 + card.slot);
    g.restore();
  }
}

/**
 * Конец порванной нити опадает вокруг того, к чему она привязана.
 * @param {[number, number]} anchor
 * @param {[number, number]} end
 * @param {number} k
 * @returns {[number, number]}
 */
export function fall([ax, ay], [ex, ey], k) {
  const angle = DROP * k * (ex >= ax ? 1 : -1);
  const [dx, dy] = [(ex - ax) * 0.92, (ey - ay) * 0.92]; // разрыв — щель посередине
  return [ax + dx * Math.cos(angle) - dy * Math.sin(angle), ay + dx * Math.sin(angle) + dy * Math.cos(angle)];
}

/**
 * Карточка ложится на лист: k — сколько уже легла.
 * @param {CanvasRenderingContext2D} g
 * @param {HTMLCanvasElement} face
 * @param {[number, number]} at
 * @param {number} k
 * @param {number} seed
 */
function laid(g, face, [x, y], k, seed) {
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
 * Прозвище: ложится рубашкой вверх и переворачивается лицом.
 * @param {CanvasRenderingContext2D} g
 * @param {{ back: HTMLCanvasElement, front: HTMLCanvasElement | null }} faces
 * @param {[number, number]} at
 * @param {number} k
 * @param {number} turn
 * @param {number} seed
 */
function turning(g, { back, front }, [x, y], k, turn, seed) {
  if (k <= 0) return;
  const face = turn >= 0.5 && front ? front : back;
  const squeeze = Math.max(0.02, Math.abs(Math.cos(Math.PI * smooth(turn))));
  g.save();
  g.translate(x, y);
  g.scale(squeeze, 1);
  laid(g, face, [0, 0], k, seed + 40);
  g.restore();
}

/**
 * Лицо карточки человека: портрет и подпись.
 * @param {SheetCard} card
 * @param {Measure} measure
 * @param {number} smallest
 */
async function cardFace(card, measure, smallest) {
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

/**
 * Рубашка прозвища и его лицо — портрет хозяина, если прозвище переворачивают.
 * @param {SheetNickname} tag
 * @param {Measure} measure
 * @param {number} smallest
 */
async function tagFaces(tag, measure, smallest) {
  const room = TAGS.width - 2 * CARD.pad;
  const title = fit(tag.title, room, TAGS.size, smallest, measure);
  const sum = fit(tag.sum, room, TAGS.size, smallest, measure);
  const back = makeCanvas(TAGS.width, TAGS.height, (g) => {
    blank(g, FACE.back, TAGS.width, TAGS.height);
    signed(g, tag.title, TAGS.width / 2, TAGS.height * 0.4, title, measure);
    signed(g, tag.sum, TAGS.width / 2, TAGS.height * 0.75, sum, measure);
    pin(g, TAGS.width / 2, 10);
  });
  if (!tag.card) return { back, front: null };
  const owner = tag.card;
  const image = owner.image ? await loadDrawing(owner.image, owner.faces) : null;
  const front = makeCanvas(TAGS.width, TAGS.height, (g) => {
    blank(g, FACE.card, TAGS.width, TAGS.height);
    portrait(g, image, owner, { x: CARD.pad, y: CARD.pad, width: room, height: TAGS.photo });
    signed(g, tag.title, TAGS.width / 2, CARD.pad + TAGS.photo + (TAGS.height - TAGS.photo - CARD.pad) / 2, Math.min(title, TAGS.height - TAGS.photo - CARD.pad), measure);
    pin(g, TAGS.width / 2, 10);
  });
  return { back, front };
}

/** @type {(g: CanvasRenderingContext2D, color: string, width: number, height: number) => void} */
function blank(g, color, width, height) {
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
function portrait(g, image, card, box) {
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
function signed(g, text, x, y, size, measure) {
  handwriting(g, text, x - measure(text, size) / 2, y + size * 0.3, size, 1);
}

/** Булавка. @type {(g: CanvasRenderingContext2D, x: number, y: number) => void} */
function pin(g, x, y) {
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

/**
 * Часы паузы: стрелка обходит круг, пока звучит её место, в середине — сколько секунд осталось.
 * @param {CanvasRenderingContext2D} g
 * @param {Event[]} events
 * @param {number} frame
 * @param {number} fps
 */
function clock(g, events, frame, fps) {
  const event = events.find((e) => e.kind === 'clock');
  if (!event || frame < event.start) return;
  const left = Math.max(0, Math.ceil((event.end - frame) / fps));
  const angle = -Math.PI / 2 + 2 * Math.PI * passed(frame, event.start, event.end);
  g.save();
  g.globalAlpha = passed(frame, event.start, event.start + CLOCK.fade);
  g.translate(CLOCK.x, CLOCK.y);
  g.fillStyle = FACE.card;
  g.strokeStyle = INK;
  g.lineWidth = 6;
  g.beginPath();
  g.arc(0, 0, CLOCK.r, 0, 2 * Math.PI);
  g.fill();
  g.stroke();
  g.lineWidth = 4;
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * 2 * Math.PI;
    g.beginPath();
    g.moveTo(Math.cos(a) * CLOCK.r * 0.8, Math.sin(a) * CLOCK.r * 0.8);
    g.lineTo(Math.cos(a) * CLOCK.r * 0.92, Math.sin(a) * CLOCK.r * 0.92);
    g.stroke();
  }
  g.fillStyle = CLOCK.digits;
  g.font = `${CLOCK.size}px "${DISPLAY}"`;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(String(left), 0, 4);
  g.lineWidth = 5;
  g.lineCap = 'round';
  g.beginPath();
  g.moveTo(0, 0);
  g.lineTo(Math.cos(angle) * CLOCK.r * 0.85, Math.sin(angle) * CLOCK.r * 0.85);
  g.stroke();
  g.restore();
}


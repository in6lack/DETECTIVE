// Лист Киры: строки описи слева, карточки людей по кругу около жертвы, прозвища из книги внизу, красные нити.
// Где что лежит, задают места из задания, поэтому от плана к плану вещь не сдвигается.
import { aim, look } from '../camera.js';
import { CARD, FACE, blank, cardFace, laid, pin, portrait, signed } from '../cards.js';
import { column } from '../column.js';
import { loadDrawing } from '../drawing.js';
import { GRAPHITE, HAND, INK, PRINT, clamp, easeOut, fit, makeCanvas, measurer, passed, smooth } from '../kit.js';
import limits from '../limits.json' with { type: 'json' };
import { handwriting, loadPaper, oldFilm, paper, pencilCircle, pencilLine } from '../paper.js';

/** @import { Draw, Event, SheetCard, SheetLine, SheetNickname, SheetView } from '../types.js' */
/** @import { Box } from '../camera.js' */
/** @import { Measure } from '../kit.js' */

export const LINES = { x: 80, top: 130, bottom: 1010, width: 860, size: 44, step: 80, least: 56 };
// Карточки вокруг жертвы: до oval — по овалу с полуосями rx и ry, больше по нему не разойдётся — по краям квадрата 3 × 3
// с шагом dx, dy.
export const RING = { x: 1445, y: 440, rx: 333, ry: 295, oval: 6, dx: 300, dy: 275, most: limits.ring };
export const TAGS = { y: 962, left: 1000, right: 1900, width: 200, height: 160, size: 44, photo: 104 };
// Часы паузы — карманный секундомер: латунный корпус, кремовый циферблат с цифрами I–X, стрелка «бреге». Стоят над
// строками описи левее карточек; jump_s — за сколько стрелка перепрыгивает к следующему делению.
export const CLOCK = { x: 880, y: 158, r: 100, crown: 45, room: 24, fade: 8, jump_s: 0.1, numerals: 10 };
const BRASS = { body: '#a8874f', light: '#d6bd86', dark: '#5e4524' };
const ROMAN = ['X', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX'];
// Места по краям квадрата в его шагах от середины, от верха по часовой стрелке, как и по овалу.
const EIGHT = [[0, -1], [1, -1], [1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1]];
const SEVEN = [[0, -1], [1, -1], [1, 0], [0.5, 1], [-0.5, 1], [-1, 0], [-1, -1]];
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
  const measure = measurer(HAND);
  /** @type {Map<string, HTMLCanvasElement>} */
  const faces = new Map();
  for (const card of view.cards) faces.set(card.name, await cardFace(card, measure, view.smallest));
  /** @type {Map<string, { back: HTMLCanvasElement, front: HTMLCanvasElement | null }>} */
  const tags = new Map();
  for (const tag of view.nicknames) tags.set(tag.name, await tagFaces(tag, measure, view.smallest));
  const ys = rows(view.slots.rows);
  const timed = view.events.some((event) => event.kind === 'clock');
  const lines = [...view.lines, ...view.notes].map((line) => ({
    ...line,
    y: ys[line.row],
    size: fit(line.text, lineRoom(ys[line.row], timed), LINES.size, view.smallest, measure),
  }));
  const boxes = places(view, lines, measure);
  const camera = view.close === null ? null : boxes.get(view.close) ?? null;
  if (view.close !== null && camera === null) throw new Error(`крупно ${view.close} — этого на листе нет`);
  const solids = [...view.cards, ...view.nicknames].map((item) => /** @type {Box} */ (boxes.get(item.name)));

  return (g, frame) => {
    paper(g);
    g.save();
    look(g, aim(camera, frame, view.length, solids));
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

/** Линии строк столбца; короткий столбец стоит посередине высоты: ниже часов паузы и вровень с карточками. @param {number} count */
export function rows(count) {
  const ys = column(count, LINES);
  const spare = LINES.bottom - (ys.at(-1) ?? LINES.bottom);
  return ys.map((y) => y + spare / 2);
}

/**
 * Ширина строки с линией y: рядом с часами паузы — до их корпуса.
 * @param {number} y
 * @param {boolean} timed есть ли в плане часы
 */
export function lineRoom(y, timed) {
  const [top, bottom] = [CLOCK.y - CLOCK.r - CLOCK.crown, CLOCK.y + CLOCK.r];
  const beside = timed && y > top && y - LINES.size < bottom;
  return beside ? CLOCK.x - CLOCK.r - CLOCK.room - LINES.x : LINES.width;
}

/**
 * Середина карточки: −1 — в середине круга, остальные — по кругу от верха по часовой стрелке.
 * @param {number} slot
 * @param {number} count
 * @returns {[number, number]}
 */
export function ringAt(slot, count) {
  if (slot < 0) return [RING.x, RING.y];
  if (count > RING.oval) {
    const [column, row] = (count === 7 ? SEVEN : EIGHT)[slot];
    return [RING.x + column * RING.dx, RING.y + row * RING.dy];
  }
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
  const ys = rows(view.slots.rows);
  const [first, last] = [ys[0] ?? LINES.top, ys.at(-1) ?? LINES.top];
  boxes.set('lines', { x: LINES.x - LINE_ROOM.x, y: first - LINES.size * 1.4, width: LINES.width + 2 * LINE_ROOM.x, height: last - first + LINES.size * 2.4 });
  const ring = Array.from({ length: view.slots.ring }, (_, slot) => ringAt(slot, view.slots.ring));
  const xs = ring.map(([x]) => x);
  const tops = ring.map(([, y]) => y);
  boxes.set('cards', {
    x: Math.min(...xs, RING.x) - CARD.width / 2 - RING_ROOM.x,
    y: Math.min(...tops, RING.y) - CARD.height / 2 - RING_ROOM.y,
    width: Math.max(...xs, RING.x) - Math.min(...xs, RING.x) + CARD.width + 2 * RING_ROOM.x,
    height: Math.max(...tops, RING.y) - Math.min(...tops, RING.y) + CARD.height + 2 * RING_ROOM.y,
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

/**
 * Где стрелка часов, в делениях от верха: прыгает на каждом тике и встаёт на следующее деление за jump кадров;
 * делений столько, сколько тиков в событии.
 * @param {Event} event
 * @param {number} frame
 * @param {number} jump
 */
export function clockHand(event, frame, jump) {
  const tick = event.tick ?? 1;
  const total = Math.max(1, Math.round((event.end - event.start) / tick));
  const since = Math.max(0, frame - event.start);
  const done = Math.min(total, Math.floor(since / tick)); // сколько тиков прозвучало после первого
  const at = done === 0 ? 0 : done - 1 + easeOut(clamp((since - done * tick) / Math.max(1, jump)));
  return { at, total };
}

/**
 * Часы паузы: карманный секундомер, стрелка прыгает на тиках, оставшееся время заштриховано карандашом.
 * @param {CanvasRenderingContext2D} g
 * @param {Event[]} events
 * @param {number} frame
 * @param {number} fps
 */
function clock(g, events, frame, fps) {
  const event = events.find((e) => e.kind === 'clock');
  if (!event || frame < event.start) return;
  const { at, total } = clockHand(event, frame, CLOCK.jump_s * fps);
  const r = CLOCK.r;
  const top = -Math.PI / 2;
  const hand = top + (2 * Math.PI * at) / total;
  g.save();
  g.globalAlpha = passed(frame, event.start, event.start + CLOCK.fade);
  g.translate(CLOCK.x, CLOCK.y);
  watchCase(g, r);
  // Циферблат: эмаль, дорожка делений, римские цифры.
  g.fillStyle = FACE.card;
  g.beginPath();
  g.arc(0, 0, r * 0.84, 0, 2 * Math.PI);
  g.fill();
  g.strokeStyle = INK;
  g.lineWidth = 1.5;
  g.beginPath();
  g.arc(0, 0, r * 0.76, 0, 2 * Math.PI);
  g.stroke();
  for (let i = 0; i < CLOCK.numerals * 5; i++) {
    const a = top + (i / (CLOCK.numerals * 5)) * 2 * Math.PI;
    const inner = i % 5 === 0 ? 0.68 : 0.72;
    g.lineWidth = i % 5 === 0 ? 3 : 1.2;
    g.beginPath();
    g.moveTo(Math.cos(a) * r * inner, Math.sin(a) * r * inner);
    g.lineTo(Math.cos(a) * r * 0.76, Math.sin(a) * r * 0.76);
    g.stroke();
  }
  g.fillStyle = INK;
  g.font = `${Math.round(r * 0.2)}px "${PRINT}"`;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  ROMAN.forEach((numeral, i) => {
    const a = top + (i / CLOCK.numerals) * 2 * Math.PI;
    g.fillText(numeral, Math.cos(a) * r * 0.53, Math.sin(a) * r * 0.53 + 1);
  });
  // Оставшееся время: сектор от стрелки до верха, заштрихованный карандашом.
  if (at < total) {
    g.save();
    g.beginPath();
    g.moveTo(0, 0);
    g.arc(0, 0, r * 0.66, hand, top + 2 * Math.PI);
    g.closePath();
    g.clip();
    g.strokeStyle = GRAPHITE;
    g.globalAlpha *= 0.45;
    g.lineWidth = 1.4;
    for (let x = -r; x <= r; x += 5) {
      g.beginPath();
      g.moveTo(x - r, r);
      g.lineTo(x + r, -r);
      g.stroke();
    }
    g.restore();
  }
  // Стрелка «бреге»: тонкая игла с открытым кружком у острия и противовесом.
  g.rotate(hand + Math.PI / 2);
  g.strokeStyle = INK;
  g.fillStyle = INK;
  g.lineCap = 'round';
  g.lineWidth = 2.5;
  g.beginPath();
  g.moveTo(0, r * 0.22);
  g.lineTo(0, -r * 0.74);
  g.stroke();
  g.lineWidth = 2;
  g.beginPath();
  g.arc(0, -r * 0.5, r * 0.06, 0, 2 * Math.PI);
  g.stroke();
  g.beginPath();
  g.arc(0, r * 0.2, r * 0.07, 0, 2 * Math.PI);
  g.fill();
  g.beginPath();
  g.arc(0, 0, r * 0.06, 0, 2 * Math.PI);
  g.fillStyle = BRASS.body;
  g.fill();
  g.stroke();
  g.restore();
}

/**
 * Корпус карманных часов: тень, ушко и заводная головка сверху, латунный ободок и блик на стекле.
 * @param {CanvasRenderingContext2D} g
 * @param {number} r
 */
function watchCase(g, r) {
  g.save();
  g.shadowColor = FACE.shadow;
  g.shadowBlur = 14;
  g.shadowOffsetX = 4;
  g.shadowOffsetY = 6;
  g.fillStyle = BRASS.body;
  g.beginPath();
  g.arc(0, 0, r, 0, 2 * Math.PI);
  g.fill();
  g.restore();
  g.strokeStyle = BRASS.dark;
  g.fillStyle = BRASS.body;
  // Ушко и головка.
  g.lineWidth = 6;
  g.beginPath();
  g.ellipse(0, -r - r * 0.34, r * 0.2, r * 0.16, 0, 0, 2 * Math.PI);
  g.stroke();
  g.lineWidth = 2;
  g.fillRect(-r * 0.13, -r - r * 0.2, r * 0.26, r * 0.22);
  g.strokeRect(-r * 0.13, -r - r * 0.2, r * 0.26, r * 0.22);
  for (let x = -r * 0.09; x <= r * 0.09; x += r * 0.06) {
    g.beginPath();
    g.moveTo(x, -r - r * 0.18);
    g.lineTo(x, -r);
    g.stroke();
  }
  // Ободок: светлая грань сверху слева, тёмная снизу справа.
  const rim = g.createLinearGradient(-r, -r, r, r);
  rim.addColorStop(0, BRASS.light);
  rim.addColorStop(0.5, BRASS.body);
  rim.addColorStop(1, BRASS.dark);
  g.fillStyle = rim;
  g.beginPath();
  g.arc(0, 0, r, 0, 2 * Math.PI);
  g.fill();
  g.strokeStyle = INK;
  g.lineWidth = 3;
  g.stroke();
  g.lineWidth = 1.5;
  g.beginPath();
  g.arc(0, 0, r * 0.9, 0, 2 * Math.PI);
  g.stroke();
}


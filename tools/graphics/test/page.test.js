// Расчёты страницы: наезд, вспышка, строки описи. Сами рисунки смотрят глазами.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';
import { eye } from '../page/evidence/evidence.js';
import { shapesSource } from '../page/evidence/shapes.js';
import { MOST_FACES, ovals } from '../page/drawing.js';
import { SLICE, aim } from '../page/camera.js';
import { fit, passed, random } from '../page/kit.js';
import { wrap } from '../page/views/card.js';
import { LEDGER_PAGE, LIST, NOTEBOOK, ledgerRows, placeColumns, placeLedger, placeList, fainter, printed, underRows, underlined } from '../page/views/document.js';
import { current, layout, strokes } from '../page/views/inventory.js';
import { blackout, darkness, framing, light } from '../page/views/picture.js';
import { around } from '../page/views/faces.js';
import { layoutTag, layoutWords } from '../page/views/cover.js';
import { CARD, sight } from '../page/cards.js';
import { AREA, DOT, GRID, WIDE, along, gridAt, home, layout as house, obstacles, ringAround, screen, walls, whereabouts } from '../page/views/house.js';
import { NAME, choose, cost, fading, inside, leaderOf, namer, spots } from '../page/views/names.js';
import { AXIS, ROWS, inWindow, present, rowsAt, stagger, timeX } from '../page/views/hours.js';
import { CLOCK, LINES, RING, TAGS, clockHand, fall, lineRoom, ringAt, rows, tagAt } from '../page/views/sheet.js';
import { noise } from '../page/weather.js';

/** @import { Event, InventoryLine, Spot } from '../page/types.js' */

const RATIO = 1088 / 1920;

/** @param {number} number @returns {InventoryLine} */
const line = (number) => ({ number, text: 'x', evidence: null, image: null, faces: [], crop: null, missing: null });
/** @param {number} value @param {number} start @param {number} end @returns {Event} */
const write = (value, start, end) => ({ kind: 'write', value, start, end });

test('доля отрезка не выходит за края', () => {
  assert.deepEqual([passed(-5, 0, 10), passed(5, 0, 10), passed(15, 0, 10)], [0, 0.5, 1]);
  assert.deepEqual([passed(9, 10, 10), passed(10, 10, 10)], [0, 1]);
});

test('у одного семени случайность одна и та же', () => {
  const [a, b, c] = [random(1), random(1), random(2)];
  const numbers = [a(), a(), a()];
  assert.deepEqual(numbers, [b(), b(), b()]);
  assert.notEqual(numbers[0], c());
});

test('картинка закрывает кадр при любом наезде', () => {
  for (const focus of /** @type {[number, number][]} */ ([[0, 0], [0.5, 0.5], [1, 1]])) {
    for (const zoom of /** @type {[number, number][]} */ ([[1, 1.1], [1.4, 1]])) {
      for (const ratio of [RATIO, 0.5, 1]) {
        for (const frame of [0, 10, 59]) {
          const { x, y, width, height } = framing({ zoom, focus, length: 60 }, ratio, frame);
          assert.ok(x <= 0 && y <= 0 && x + width >= 1919.99 && y + height >= 1079.99, `${focus} ${zoom} ${ratio}`);
        }
      }
    }
  }
});

test('наезд идёт от первой крупности ко второй', () => {
  const widths = [0, 30, 59].map((frame) => framing({ zoom: [1, 1.1], focus: [0.5, 0.5], length: 60 }, RATIO, frame).width);
  assert.equal(widths[0], 1920);
  assert.ok(widths[0] < widths[1] && widths[1] < widths[2]);
  assert.ok(Math.abs(widths[2] - 1920 * 1.1) < 1e-6);
});

test('овалы лиц — в точках картинки', () => {
  /** @type {{ at: [number, number], size: [number, number] }} */
  const face = { at: [0.5, 0.25], size: [0.1, 0.2] };
  assert.deepEqual(ovals([face, face], 200, 100), [100, 25, 20, 20, 100, 25, 20, 20]);
  assert.throws(() => ovals(Array(MOST_FACES + 1).fill(face), 200, 100), /затушевать можно 12/);
});

test('лицо на листе — посередине куска, видно с запасом и без искажения', () => {
  for (const size of /** @type {[number, number][]} */ ([[0.02, 0.05], [0.1, 0.05]])) {
    const part = around({ at: [0.5, 0.25], size }, 1920, 1088, 960 / 1080);
    assert.ok(Math.abs(part.width / part.height - 960 / 1080) < 1e-9);
    assert.ok(Math.abs(part.x + part.width / 2 - 960) < 1e-6 && Math.abs(part.y + part.height / 2 - 272) < 1e-6);
    assert.ok(part.width > 2 * 1.5 * size[0] * 1920 && part.height > 2 * 1.5 * size[1] * 1088);
  }
});

test('вспышка вспыхивает на своём кадре и гаснет к концу', () => {
  const flash = { start: 10, end: 30 };
  assert.deepEqual([9, 10, 30, 40].map((frame) => light(flash, frame)), [0, 1, 0, 0]);
  assert.ok(light(flash, 15) > light(flash, 25));
});

test('темно до последней вспышки', () => {
  const flashes = [{ start: 10, end: 20 }, { start: 40, end: 60 }];
  assert.deepEqual([0, 10, 25, 40, 100].map((frame) => darkness(0.5, flashes, frame)), [0.5, 0, 0.5, 0, 0]);
  assert.equal(darkness(0.5, [], 100), 0.5);
});

test('картинка гаснет до чёрного и остаётся чёрной, а выходит из него с первого кадра плана', () => {
  const out = { value: 'out', start: 10, end: 30 };
  const back = { value: 'in', start: 50, end: 70 };
  assert.deepEqual([0, 10, 30, 100].map((frame) => blackout([out], frame)), [0, 0, 1, 1]);
  assert.deepEqual([0, 50, 70, 100].map((frame) => blackout([back], frame)), [1, 1, 0, 0]);
  assert.deepEqual([0, 40, 100].map((frame) => blackout([out, back], frame)), [0, 1, 0]);
  assert.ok(blackout([out], 15) < blackout([out], 25));
  assert.equal(blackout([], 5), 0);
});

test('строки описи помещаются на лист, сколько бы их ни было', () => {
  assert.deepEqual(layout(2), [250, 368]);
  const eleven = layout(11);
  assert.equal(eleven.length, 11);
  assert.ok(eleven[10] <= 960 && eleven[1] - eleven[0] > 60);
  assert.deepEqual([layout(0), layout(1)], [[], [250]]);
});

test('видна улика последней начатой строки', () => {
  const pens = strokes({ lines: [line(1), line(2), line(3)], written: 1, reveal: 20, events: [write(2, 30, 50), write(3, 80, 99)] });
  assert.deepEqual(pens.map((pen) => pen.start), [-20, 30, 80]);
  assert.deepEqual([0, 29, 30, 79, 80].map((frame) => current(pens, frame)), [0, 0, 1, 1, 2]);
  const empty = strokes({ lines: [line(1)], written: 0, reveal: 20, events: [write(1, 5, 9)] });
  assert.equal(current(empty, 4), -1);
});

test('строка без своего события — ошибка задания', () => {
  assert.throws(() => strokes({ lines: [line(4)], written: 0, reveal: 20, events: [] }), /строку 4 не пишут/);
});

test('взгляд обходит вещь и приближается', () => {
  /** @type {{ from: [number, number, number], to: [number, number, number] }} */
  const view = { from: [0, 3, 4], to: [0, 0, 0] };
  const far = (/** @type {number[]} */ point) => Math.hypot(...point);
  assert.ok(Math.abs(far(eye(view, 0)) - 5) < 1e-9 && far(eye(view, 1)) < 5);
  assert.ok(eye(view, 0)[0] < 0 && eye(view, 1)[0] > 0);
});

test('туман сходится краями', () => {
  const value = noise(6, 31);
  for (const v of [0, 0.2, 0.5]) assert.ok(Math.abs(value(0, v) - value(1, v)) < 1e-9);
});

test('длинный текст карточки делится по словам', () => {
  const measure = (/** @type {string} */ text) => text.length;
  assert.deepEqual(wrap('one two three', 7, measure), ['one two', 'three']);
  assert.deepEqual(wrap('unbreakable', 3, measure), ['unbreakable']);
});

test('надпись ужимается до ширины, но не мельче порога', () => {
  const measure = (/** @type {string} */ text, /** @type {number} */ size) => text.length * size * 0.5;
  assert.equal(fit('abcd', 1000, 44, 36, measure), 44);
  assert.equal(fit('abcd', 80, 44, 36, measure), 40);
  assert.throws(() => fit('abcdefgh', 80, 44, 36, measure), /помещается только кеглем 20, мельче 36/);
});

test('строки листа идут сверху вниз и не выходят за низ', () => {
  const twelve = rows(12);
  assert.equal(twelve[0], LINES.top);
  assert.ok(twelve.every((y, i) => i === 0 || y > twelve[i - 1]));
  assert.ok(twelve[11] <= LINES.bottom && twelve[1] - twelve[0] >= 70);
  for (const count of [1, 5]) {
    const few = rows(count);
    assert.equal(few[0] - LINES.top, LINES.bottom - few[count - 1], 'короткий столбец стоит посередине высоты');
  }
});

/** @param {[number, number]} at @param {number} width @param {number} height */
const box = ([x, y], width, height) => ({ left: x - width / 2, right: x + width / 2, top: y - height / 2, bottom: y + height / 2 });
/** @param {ReturnType<typeof box>} a @param {ReturnType<typeof box>} b */
const overlap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

test('карточки вокруг жертвы, прозвища и строки листа не налезают друг на друга и не выходят за кадр', () => {
  for (let count = 1; count <= RING.most; count++) {
    const cards = Array.from({ length: count + 1 }, (_, i) => box(ringAt(i - 1, count), CARD.width, CARD.height));
    const tags = [0, 1, 2, 3].map((slot) => box([tagAt(slot, 4), TAGS.y], TAGS.width, TAGS.height));
    const all = [...cards, ...tags];
    all.forEach((a, i) => all.slice(i + 1).forEach((b) => assert.ok(!overlap(a, b), `${count}, ${i}: ${JSON.stringify(a)} ${JSON.stringify(b)}`)));
    for (const b of all) assert.ok(b.left >= LINES.x + LINES.width && b.right <= 1920 && b.top >= 0 && b.bottom <= 1080, `${count}`);
  }
});

test('карточки лежат от верха по часовой стрелке при любом их числе', () => {
  for (const count of [5, 7, 8]) {
    const turns = Array.from({ length: count }, (_, slot) => {
      const [x, y] = ringAt(slot, count);
      return (Math.atan2(x - RING.x, RING.y - y) + 2 * Math.PI + 1e-9) % (2 * Math.PI);
    });
    assert.ok(turns[0] < 1e-6 && turns.every((turn, i) => i === 0 || turn > turns[i - 1]), `${count}: ${turns}`);
  }
});

test('строка рядом с часами паузы кончается до их корпуса, остальные — во всю ширину', () => {
  assert.deepEqual(rows(4).map((y) => lineRoom(y, false)), Array(4).fill(LINES.width));
  const [first, , , fourth] = rows(12).map((y) => lineRoom(y, true));
  assert.ok(LINES.x + first < CLOCK.x - CLOCK.r && fourth === LINES.width);
});

test('строк больше, чем помещается, — отказ, а не каша', () => {
  assert.throws(() => rows(40), /строк 40, а помещается 16/);
  for (const place of [layout, rowsAt]) assert.throws(() => place(40), /строк 40/);
  assert.throws(() => ledgerRows(80), /строк 40/);
  const measure = (/** @type {string} */ text, /** @type {number} */ size) => text.length * size * 0.5;
  const row = { head: null, text: 'a b', right: null, column: null, name: null, scrawl: false };
  assert.equal(printed({ rows: Array(8).fill(row), smallest: 36 }, measure).length, 8);
  assert.throws(() => printed({ rows: Array(11).fill(row), smallest: 36 }, measure), /не помещается/);
});

test('порванная нить опадает вниз с обеих сторон', () => {
  for (const [anchor, end] of /** @type {[number, number][][]} */ ([[[0, 0], [100, 0]], [[100, 0], [0, 0]]])) {
    const still = fall(/** @type {[number, number]} */ (anchor), /** @type {[number, number]} */ (end), 0);
    const fallen = fall(/** @type {[number, number]} */ (anchor), /** @type {[number, number]} */ (end), 1);
    assert.ok(Math.abs(still[1]) < 1e-9 && fallen[1] > 30);
  }
});

test('камера над листом: весь лист без наезда в начале, крупный план приближает, край листа не виден', () => {
  assert.deepEqual(aim(null, 0, 60), { zoom: 1, x: 0, y: 0 });
  assert.deepEqual(aim(null, 59, 60), { zoom: 1, x: 0, y: 0 }, 'весь лист весь и остаётся в кадре');
  const corner = { x: 0, y: 0, width: 200, height: 100 };
  for (const frame of [0, 59]) {
    const { zoom, x, y } = aim(corner, frame, 60);
    assert.ok(zoom > 2 && x <= 0 && y <= 0 && x + 1920 * zoom >= 1920 && y + 1080 * zoom >= 1080);
  }
  assert.ok(aim(corner, 59, 60).zoom > aim(corner, 0, 60).zoom);
});

test('разворот книги: первая половина строк слева, остальное справа', () => {
  const placed = ledgerRows(5);
  assert.deepEqual(placed.map((row) => row.page), [0, 0, 0, 1, 1]);
  assert.deepEqual([placed[0].y, placed[3].y], [LEDGER_PAGE.top, LEDGER_PAGE.top]);
});

test('стены плана: общий край — одна линия, в проёме двери стены нет', () => {
  /** @type {[number, number, number, number][]} */
  const rooms = [[0, 0, 10, 10], [10, 0, 10, 10]];
  /** @type {[[number, number], [number, number]][]} */
  const doors = [[[10, 4], [10, 6]], [[2, 10], [4, 10]]];
  const key = (/** @type {[[number, number], [number, number]]} */ [[a, b], [c, d]]) => `${a},${b}-${c},${d}`;
  const made = walls(rooms, doors).map(key).sort();
  assert.deepEqual(made, ['0,0-0,10', '0,0-20,0', '0,10-2,10', '10,0-10,4', '10,6-10,10', '20,0-20,10', '4,10-20,10'].sort());
  // 0,1 + 0,2 — это 0,30000000000000004: стена всё равно одна, и проём в ней открыт.
  const shared = walls([[0.1, 0, 0.2, 10], [0.3, 0, 5, 10]], [[[0.3, 4], [0.3, 6]]]).map(key);
  assert.deepEqual(shared.filter((line) => line.startsWith('0.3,')).sort(), ['0.3,0-0.3,4', '0.3,6-0.3,10']);
});

const FLOORS = {
  floors: [{ name: 'ground', title: 'Ground floor' }, { name: 'first', title: 'First floor' }],
  rooms: [{ floor: 'ground', box: /** @type {[number, number, number, number]} */ ([0, 0, 20, 36]) }, { floor: 'first', box: /** @type {[number, number, number, number]} */ ([0, 0, 20, 36]) }],
  stairs: [],
  labels: [{ floor: 'ground', at: /** @type {[number, number]} */ ([10, 39.5]), text: 'Street' }],
  cards: [{ name: 'vic', slot: 0, title: 'Vic', image: null, faces: [], crop: null, missing: null }],
};

test('этажи ложатся рядом в своё место кадра, слева от карточек, и не налезают друг на друга', () => {
  const plan = house(FLOORS);
  const [g0, g1] = [screen(plan, 'ground', [0, -1.5]), screen(plan, 'ground', [20, 41])];
  const [f0, f1] = [screen(plan, 'first', [0, -1.5]), screen(plan, 'first', [20, 41])];
  for (const [x, y] of [g0, g1, f0, f1]) assert.ok(x >= AREA.x - 1e-6 && x <= AREA.x + AREA.width + 1e-6 && y >= AREA.y && y <= AREA.y + AREA.height + 1e-6);
  assert.ok(g1[0] < f0[0], 'первый этаж правее нижнего');
  assert.equal(g0[1], f0[1]);
  assert.ok(AREA.x + AREA.width < gridAt(0, GRID.roomy)[0] - CARD.width / 2);
  assert.throws(() => screen(plan, 'attic', [0, 0]), /этажа attic на плане нет/);
});

test('план без карточек стоит посередине кадра', () => {
  const plan = house({ ...FLOORS, cards: [] });
  const [left, right] = [screen(plan, 'ground', [-1.5, 0])[0], screen(plan, 'first', [21.5, 0])[0]];
  assert.ok(Math.abs((left + right) / 2 - 960) < 1e-6);
});

test('без карточек широкие этажи занимают всю ширину кадра, рядом с карточками — только своё место', () => {
  const rooms = FLOORS.rooms.map((room) => ({ ...room, box: /** @type {[number, number, number, number]} */ ([0, 0, 33, 30]) }));
  const spread = (/** @type {typeof FLOORS.cards} */ cards) => {
    const plan = house({ ...FLOORS, rooms, cards });
    return [screen(plan, 'ground', [0, 0])[0], screen(plan, 'first', [33, 0])[0]];
  };
  const [left, right] = spread([]);
  assert.ok(left >= WIDE.x && right <= WIDE.x + WIDE.width && right - left > AREA.width);
  assert.ok(spread(FLOORS.cards)[1] <= AREA.x + AREA.width);
});

test('карточки рядом с планом не налезают друг на друга и не выходят за кадр, сколько бы их ни было', () => {
  for (let count = 1; count <= GRID.most; count++) {
    const cards = Array.from({ length: count }, (_, slot) => box(gridAt(slot, count), CARD.width, CARD.height));
    cards.forEach((a, i) => cards.slice(i + 1).forEach((b) => assert.ok(!overlap(a, b))));
    for (const b of cards) assert.ok(b.left >= 0 && b.right <= 1920 && b.top >= 0 && b.bottom <= 1080);
  }
});

/** @type {(floor: string, x: number, y: number) => Spot} */
const spot = (floor, x, y) => ({ floor, at: [x, y] });

test('точка идёт по пути, по лестнице гаснет на одном этаже и проступает на другом', () => {
  const path = [spot('ground', 0, 0), spot('ground', 10, 0), spot('first', 10, 0)];
  assert.deepEqual(along(path, 0, false), { floor: 'ground', at: [0, 0], alpha: 1 });
  const half = along(path, 5 / 14, false);
  assert.ok(Math.abs(half.at[0] - 5) < 1e-9 && half.floor === 'ground');
  const leaving = along(path, 11 / 14, false);
  const coming = along(path, 13 / 14, false);
  assert.ok(leaving.floor === 'ground' && leaving.alpha < 1 && coming.floor === 'first' && coming.alpha < 1);
  assert.deepEqual(along(path, 1, false), { floor: 'first', at: [10, 0], alpha: 1 });
  assert.ok(along(path, 0.01, true).alpha < 1, 'входящая точка проступает');
});

test('точка стоит, пока не пошла, идёт по своему пути и остаётся там, где он кончился', () => {
  const view = {
    places: { door: spot('ground', 0, 0), hall: spot('ground', 4, 0), seat: spot('ground', 4, 4) },
    routes: { in: { who: 'ann', through: ['door', 'hall'] }, sit: { who: 'ann', through: ['hall', 'seat'] }, ben: { who: 'ben', through: ['door', 'seat'] } },
    /** @type {Event[]} */
    events: [{ kind: 'walk', value: 'in', start: 10, end: 20 }, { kind: 'walk', value: 'ben', start: 12, end: 14 }, { kind: 'walk', value: 'sit', start: 30, end: 40 }],
  };
  const ann = { name: 'ann', label: 'Ann', at: null };
  assert.equal(whereabouts(ann, view, 5), null);
  assert.deepEqual(whereabouts(ann, view, 25)?.at, [4, 0]);
  assert.deepEqual(whereabouts(ann, view, 99)?.at, [4, 4]);
  assert.ok((/** @type {number} */ (whereabouts(ann, view, 35)?.at[1])) > 0);
  assert.deepEqual(whereabouts({ name: 'ann', label: 'Ann', at: 'seat' }, { ...view, events: [] }, 0)?.at, [4, 4]);
});

test('хронология: на месте — вся шкала без выходов, полосы и шкала в своих границах', () => {
  const out = [{ from: 18, to: 25, text: '' }, { from: 50, to: 57, text: '' }];
  assert.deepEqual(present(out, 60), [[0, 18], [25, 50], [57, 60]]);
  assert.deepEqual(present([{ from: 0, to: 60, text: '' }], 60), []);
  assert.deepEqual([timeX(0, 60), timeX(60, 60)], [AXIS.left, AXIS.right]);
  const five = rowsAt(5);
  assert.equal(five[0], ROWS.top);
  assert.ok(five[4] <= ROWS.bottom && five[1] - five[0] >= ROWS.size + ROWS.below);
  assert.ok(ROWS.x + ROWS.width <= AXIS.left);
});

test('окно обводит дыру каждой полосы, что в него попадает; овалы идут друг за другом и кончаются вместе', () => {
  const window = { from: 30, to: 60, text: '' };
  const out = [{ from: 18, to: 25, text: 'a' }, { from: 28, to: 33, text: 'b' }, { from: 50, to: 57, text: 'c' }];
  assert.deepEqual(inWindow(out, window).map((span) => span.text), ['b', 'c']);
  assert.deepEqual([0, 2, 4].map((j) => stagger(0, j, 5)), [0, 0, 0]);
  assert.deepEqual([0, 2, 4].map((j) => stagger(1, j, 5)), [1, 1, 1]);
  assert.ok(stagger(0.3, 0, 5) > stagger(0.3, 4, 5));
  assert.equal(stagger(0.5, 0, 1), 0.5);
});

test('у каждой улики есть и код, и запись о виде; её шейдер знает вещь, краску и всю печать', async () => {
  const folder = new URL('../page/evidence/items/', import.meta.url);
  const files = fs.readdirSync(folder);
  const names = files.filter((file) => file.endsWith('.json')).map((file) => file.slice(0, -'.json'.length));
  assert.ok(names.length > 0);
  assert.deepEqual(files.toSorted(), names.flatMap((name) => [`${name}.js`, `${name}.json`]).toSorted());
  for (const name of names) {
    /** @type {{ default: import('../page/types.js').Item }} */
    const { default: item } = await import(new URL(`${name}.js`, folder).href);
    assert.deepEqual(item.view, JSON.parse(fs.readFileSync(new URL(`${name}.json`, folder), 'utf8')), `${name}: чужая запись`);
    const source = shapesSource(item.code);
    for (const part of ['vec2 thing(vec3 p) {', 'vec3 surface(int material, vec3 p, vec3 n) {'])
      assert.equal(source.split(part).length, 2, `${name}: ${part}`);
    const printed = [...source.matchAll(/uniform sampler2D (\w+);/g)].map((found) => found[1]);
    assert.deepEqual(printed.toSorted(), Object.keys(item.prints).toSorted(), `${name}: печать`);
    const materials = [...source.matchAll(/const float ([A-Z]+ = [^;]+);/g)]
      .flatMap((found) => found[1].split(', '))
      .filter((one) => !one.startsWith('COUNT'))
      .map((one) => one.split(' = ')[1]);
    assert.equal(new Set(materials).size, materials.length, `${name}: два материала под одним номером`);
  }
});

test('в блокноте заголовок каждого столбца наверху, строки под ним по порядку и в своём столбце', () => {
  /** @param {string} text @param {0 | 1} column @param {boolean} head */
  const row = (text, column, head = false) => ({ text: head ? null : text, head: head ? text : null, right: null, scrawl: false, name: text, column });
  const rows = [row('Cognac', 0, true), row('Stroud', 0), row('Cut', 1, true), row('Hale', 0), row('Cole', 1)];
  const placed = placeColumns({ rows, smallest: 36 }, (text, size) => text.length * size * 0.5);
  const at = Object.fromEntries(placed.map((p) => [p.row.name, p.box]));
  assert.equal(at.Cognac.y, at.Cut.y);
  assert.ok(at.Cognac.y < at.Stroud.y && at.Stroud.y < at.Hale.y);
  assert.equal(at.Cole.y, at.Stroud.y);
  const divider = (NOTEBOOK.left[0] + NOTEBOOK.room + NOTEBOOK.left[1]) / 2 - 20;
  for (const p of placed) {
    const [left, right] = [p.box.x, p.box.x + p.box.width];
    assert.ok(p.row.column === 0 ? right < divider : left > divider, `${p.row.name} залез за черту`);
    assert.ok(p.box.y + p.box.height < NOTEBOOK.bottom + NOTEBOOK.size);
  }
});

test('записи списка блокнота идут с новой линейки, длинная переносится, и всё остаётся на странице', () => {
  /** @param {string} text */
  const row = (text) => ({ text, head: null, right: null, scrawl: false, name: text, column: null });
  const measure = (/** @type {string} */ text, /** @type {number} */ size) => text.length * size * 0.5;
  const long = 'The widow in their doorway said good night to them';
  const placed = placeList({ rows: [row('Lamp'), row(long), row('Stair')], smallest: 36 }, measure);
  assert.deepEqual(placed.map((p) => p.lines.length), [1, 2, 1]);
  assert.deepEqual(placed.map((p) => Math.round(p.box.y - placed[0].box.y)), [0, LIST.step, 3 * LIST.step]);
  assert.equal(placed[1].lines.join(' '), long);
  const { x, width } = NOTEBOOK.page;
  for (const { box } of placed) assert.ok(box.x > x && box.x + box.width < x + width);
  assert.throws(() => placeList({ rows: Array.from({ length: 20 }, () => row('Lamp')), smallest: 36 }, measure), /не помещается/);
  assert.throws(() => placeList({ rows: [row('W'.repeat(90))], smallest: 36 }, measure), /не помещается на странице/); // одно слово шире строки
  assert.throws(() => placeList({ rows: [row('Lamp')], smallest: 180 }, measure), /не помещается на странице/);
});

test('черта под записью списка — под каждой её строкой, по тексту, ниже букв', () => {
  /** @param {string} text */
  const row = (text) => ({ text, head: null, right: null, scrawl: false, name: text, column: null });
  const measure = (/** @type {string} */ text, /** @type {number} */ size) => text.length * size * 0.5;
  const long = 'The widow in their doorway said good night to them';
  const [, placed] = placeList({ rows: [row('Lamp'), row(long)], smallest: 36 }, measure);
  const under = underRows(placed, 'notebook', measure);
  assert.equal(under.length, 2);
  under.forEach(([[ax, ay], [bx]], i) => {
    const base = placed.box.y + placed.size * 0.85 + i * LIST.step;
    assert.ok(ay > base && ay < base + LIST.step / 2, 'под буквами, но не на следующей строке');
    assert.ok(Math.abs(bx - ax - measure(placed.lines[i], placed.size)) <= 12, 'длиной в текст строки');
  });
  assert.equal(under[1][0][0] - under[0][0][0], LIST.indent, 'продолжение записи — с отступом');
});

test('черта проводится, держится, пока строку читают, и бледнеет после её слов', () => {
  /** @type {Event} */
  const event = { kind: 'underline', value: 'lamp', start: 100, end: 200, draw: 10, fade: 20 };
  assert.deepEqual(underlined(event, 100), { drawn: 0, strength: 1 });
  assert.ok(underlined(event, 105).drawn > 0 && underlined(event, 105).drawn < 1);
  assert.deepEqual(underlined(event, 150), { drawn: 1, strength: 1 });
  assert.deepEqual(underlined(event, 200), { drawn: 1, strength: 1 });
  assert.equal(underlined(event, 210).strength, 0.5);
  assert.equal(underlined(event, 220).strength, 0, 'черты больше нет: блокнот не исписан красным');
  assert.deepEqual([fainter('#b3121d', 1), fainter('#b3121d', 0.5), fainter('#b3121d', 0)], ['#b3121dff', '#b3121d80', '#b3121d00']);
});

test('строка книги с суммой обводится вместе с суммой у правого края страницы', () => {
  /** @param {string} text @param {string | null} right */
  const row = (text, right) => ({ text, head: null, right, scrawl: false, name: text, column: null });
  const [owl, plain] = placeLedger({ rows: [row('The Owl', '£5'), row('Paid', null)], smallest: 36 }, (text, size) => text.length * size * 0.5);
  const page = 1920 / 2 - LEDGER_PAGE.gutter - LEDGER_PAGE.left;
  assert.ok(owl.box.x + owl.box.width >= LEDGER_PAGE.left + page - 10, 'сумма внутри рамки');
  assert.ok(plain.box.width < page / 2, 'строка без суммы — по своему тексту');
});

test('окно портрета показывает записанный кусок целиком: недостающее берёт из картинки, а не срезает', () => {
  const [width, height] = [1920, 1088];
  const room = /** @type {[number, number]} */ ([CARD.width - 2 * CARD.pad, CARD.photo]);
  // Кусок Хейла из sheet.yaml: высокий, а окно широкое. Раньше окно срезало ему голову.
  const crop = /** @type {[number, number, number, number]} */ ([0.25, 0.02, 0.408, 0.9]);
  const [x, y, w, h] = sight(crop, width, height, ...room);
  const [cx, cy, cw, ch] = [crop[0] * width, crop[1] * height, crop[2] * width, crop[3] * height];
  assert.ok(x <= cx + 1e-6 && x + w >= cx + cw - 1e-6, 'кусок целиком по ширине');
  assert.ok(y <= cy + 1e-6 && y + h >= cy + ch - 1e-6, 'кусок целиком по высоте');
  assert.ok(Math.abs(w / h - room[0] / room[1]) < 1e-9, 'пропорции окна');
  assert.ok(x >= 0 && y >= 0 && x + w <= width && y + h <= height, 'внутри картинки');
  // У края картинки окно сдвигается внутрь, а не выходит за неё.
  const [ex] = sight([0, 0.1, 0.2, 0.8], width, height, ...room);
  assert.equal(ex, 0);
  // Кусок, который в окне этих пропорций не уместить, — отказ с причиной.
  assert.throws(() => sight([0.45, 0, 0.1, 1], 400, 1088, ...room), /не уместить/);
});

test('крупно прозвища: край кадра не режет карточки листа ни в начале наезда, ни в конце', () => {
  // Раскладка сцены 10: Джимми в середине, пятеро по кругу, четыре прозвища внизу. Раньше верх кадра оставлял от
  // карточки Джимми полоску с подписью.
  /** @type {(at: [number, number], width: number, height: number) => import('../page/camera.js').Box} */
  const around = ([x, y], width, height) => ({ x: x - width / 2, y: y - height / 2, width, height });
  const cards = [-1, 0, 1, 2, 3, 4].map((slot) => around(ringAt(slot, 5), CARD.width, CARD.height));
  const tags = [0, 1, 2, 3].map((slot) => around([tagAt(slot, 4), TAGS.y], TAGS.width, TAGS.height));
  const close = around([(TAGS.left + TAGS.right) / 2, TAGS.y], TAGS.right - TAGS.left, TAGS.height + 40);
  for (const frame of [0, 59]) {
    const { zoom, x, y } = aim(close, frame, 60, [...cards, ...tags]);
    const sight = { x: -x / zoom, y: -y / zoom, width: 1920 / zoom, height: 1080 / zoom };
    for (const box of [...cards, ...tags]) {
      const w = Math.max(0, Math.min(box.x + box.width, sight.x + sight.width) - Math.max(box.x, sight.x));
      const h = Math.max(0, Math.min(box.y + box.height, sight.y + sight.height) - Math.max(box.y, sight.y));
      const seen = (w * h) / (box.width * box.height);
      assert.ok(seen <= SLICE || seen >= 1 - SLICE, `карточка видна на ${Math.round(seen * 100)} %`);
    }
    for (const tag of tags) assert.ok(tag.x >= sight.x && tag.x + tag.width <= sight.x + sight.width, 'прозвища целиком');
  }
});

test('крупно почти весь лист: наезд резал бы крайнюю карточку — план стоит без наезда', () => {
  // План 9.3: строки описи слева во весь рост листа, карточка у правого края.
  const lines = { x: 60, y: 68, width: 900, height: 986 };
  const card = { x: 1624, y: 234, width: 276, height: 230 };
  assert.deepEqual(aim(lines, 0, 60, [card]), aim(lines, 59, 60, [card]), 'кадр не меняется');
  assert.ok(aim(lines, 59, 60).zoom > aim(lines, 0, 60).zoom, 'без карточек наезд остаётся');
  assert.throws(() => aim({ x: 0, y: 0, width: 1920, height: 1080 }, 0, 60, [{ x: -100, y: 0, width: 200, height: 100 }]), /режет карточку/);
});

test('стрелка часов стоит между тиками и прыгает на каждом, за jump кадров', () => {
  /** @type {Event} */
  const event = { kind: 'clock', value: true, start: 100, end: 350, tick: 25 };
  assert.deepEqual(clockHand(event, 100, 3), { at: 0, total: 10 }); // первый тик — часы появились, стрелка вверху
  assert.equal(clockHand(event, 124, 3).at, 0);
  assert.ok(clockHand(event, 126, 3).at > 0 && clockHand(event, 126, 3).at < 1); // прыжок к первому делению
  assert.equal(clockHand(event, 128, 3).at, 1);
  assert.equal(clockHand(event, 149, 3).at, 1);
  assert.equal(clockHand(event, 349, 3).at, 9); // последнюю секунду — на девятом, ноль совпадает с концом
});

test('обложка: слова не заходят под плашку длины, знак вопроса отдельно, мельче предела — отказ', () => {
  const measure = (/** @type {string} */ text, /** @type {number} */ size) => text.length * size * 0.6;
  const badge = 0.17;
  const free = 1920 * (1 - badge);
  const { text, band } = layoutWords('WHICH ONE IS THE KILLER?', 90, badge, measure);
  const tag = layoutTag('Can you solve it?', measure);
  assert.equal(text.body, 'WHICH ONE IS THE KILLER');
  assert.equal(text.mark, '?');
  assert.ok(text.size <= 150 && text.size >= 90);
  assert.ok(text.x >= 0 && text.x + measure('WHICH ONE IS THE KILLER?', text.size) <= free + 1e-6, 'левее плашки');
  assert.equal(text.markX, text.x + measure(text.body, text.size), 'знак вопроса — сразу за словами');
  assert.ok(text.y > band.y && text.y < 1080, 'слова — на полосе бумаги внизу');
  assert.equal(band.y + band.height, 1080);
  assert.equal(tag.text, 'CAN YOU SOLVE IT?');
  assert.ok(tag.box.x + tag.box.width <= 1920 / 2 && tag.box.y + tag.box.height < band.y, 'пометка — вверху слева');

  const short = layoutWords('WHO?', 90, badge, measure).text;
  assert.equal(short.size, 150, 'короткие — наибольшим кеглем');
  assert.equal(short.x, (1920 - measure('WHO?', 150)) / 2, 'и посередине');
  const long = layoutWords('A NOIR WHODUNIT', 90, badge, measure).text;
  assert.equal(long.size, 150, 'длинные сначала сдвигаются, а не ужимаются');
  assert.equal(long.x + measure('A NOIR WHODUNIT', 150), free, 'и кончаются у самой плашки');
  assert.equal(layoutWords('Who did it', 90, badge, measure).text.mark, '', 'нет знака — нет красного');
  assert.throws(() => layoutWords('A QUESTION FAR TOO LONG TO BE READ IN A LITTLE THUMBNAIL?', 90, badge, measure), /мельче 90/);
  assert.throws(() => layoutTag('A tag far too long for its little red plate', measure), /длиннее плашки/);
});

// Имена точек плана дома: точка радиуса 13 в (500, 500), имя шириной 150 кеглем 38.
/** @type {[number, number]} */
const AT = [500, 500];
const NAME_W = 150;
/** @type {(walls?: [[number, number], [number, number]][], boxes?: [number, number, number, number][]) => import('../page/views/names.js').Obstacles} */
const clearing = (wallsAt = [], boxes = []) => ({ walls: wallsAt, boxes, bounds: [0, 0, 1920, 1080] });
/** @type {(box: [number, number, number, number], near: import('../page/views/names.js').Obstacles) => boolean} */
const clean = (box, near) => {
  const { covered, walls: hit } = cost(box, leaderOf(AT, box, DOT), near);
  return covered === 0 && hit === 0;
};

test('имя ложится справа от точки, если там свободно', () => {
  const near = clearing();
  const at = choose(AT, NAME_W, DOT, near, null);
  const [l, t, , b] = spots(AT, NAME_W, DOT)[at];
  assert.equal(at, 0);
  assert.ok(l > AT[0] + DOT.r && t < AT[1] && b > AT[1]);
  assert.equal(leaderOf(AT, spots(AT, NAME_W, DOT)[at], DOT), null, 'вплотную — без выноски');
});

test('стена справа — имя уходит туда, где её нет, и стены не задевает', () => {
  const near = clearing([[[560, 300], [560, 700]]]);
  const at = choose(AT, NAME_W, DOT, near, null);
  assert.notEqual(at, 0);
  assert.ok(clean(spots(AT, NAME_W, DOT)[at], near));
});

test('имя не ложится на подпись комнаты, вещь или другую точку', () => {
  const blocked = spots(AT, NAME_W, DOT).slice(0, 4);
  const near = clearing([], blocked.map(([l, t, r, b]) => [l + 10, t + 5, r - 10, b - 5]));
  const box = spots(AT, NAME_W, DOT)[choose(AT, NAME_W, DOT, near, null)];
  assert.equal(cost(box, null, near).covered, 0);
});

test('тесно со всех сторон — имя относится дальше с выноской, а выноска не идёт ни через стены, ни через надписи', () => {
  // Вплотную везде занято; надпись сверху разделена проходом, через него выноске и идти.
  const blocked = spots(AT, NAME_W, DOT).slice(0, 8);
  const [l, t, r, b] = blocked[2];
  const gap = NAME.pad + 10;
  const near = clearing([], [...blocked.filter((_, i) => i !== 2), [l, t, AT[0] - gap, b], [AT[0] + gap, t, r, b]]);
  const box = spots(AT, NAME_W, DOT)[choose(AT, NAME_W, DOT, near, null)];
  assert.ok(clean(box, near));
  const line = leaderOf(AT, box, DOT);
  assert.ok(line, 'отнесённое имя держится выноской');
  assert.ok(Math.hypot(line[0][0] - AT[0], line[0][1] - AT[1]) - DOT.r < 1e-9, 'выноска начинается у края точки');
});

test('в коридоре уже имени чистого места нет — берётся место, где под ним меньше всего стены, и надписи не закрыты', () => {
  const corridor = /** @type {[[number, number], [number, number]][]} */ ([[[440, 0], [440, 1080]], [[560, 0], [560, 1080]]]);
  const near = clearing(corridor, [[600, 300, 800, 700]]);
  const box = spots(AT, NAME_W, DOT)[choose(AT, NAME_W, DOT, near, null)];
  const { covered, walls: hit } = cost(box, leaderOf(AT, box, DOT), near);
  assert.equal(covered, 0);
  const least = Math.min(...spots(AT, NAME_W, DOT).map((b) => cost(b, leaderOf(AT, b, DOT), near)).filter((c) => c.covered === 0).map((c) => c.walls));
  assert.equal(hit, least);
  assert.ok(hit > 0);
});

test('под прямоугольником лежит ровно та часть отрезка, что проходит через него', () => {
  assert.equal(inside([[0, 5], [20, 5]], [5, 0, 10, 10]), 5);
  assert.equal(inside([[7, -5], [7, 20]], [5, 0, 10, 10]), 10);
  assert.equal(inside([[0, 15], [20, 15]], [5, 0, 10, 10]), 0);
  assert.equal(inside([[12, -5], [12, 20]], [5, 0, 10, 10]), 0);
});

test('точка в дверном проёме: имя ложится над или под стеной, а не вдоль неё', () => {
  const near = clearing([[[0, 500], [480, 500]], [[520, 500], [1920, 500]]]);
  const box = spots(AT, NAME_W, DOT)[choose(AT, NAME_W, DOT, near, null)];
  assert.ok(clean(box, near));
  assert.ok(box[3] < 500 || box[1] > 500);
});

test('имя не встаёт вплотную к надписи: между ними зазор', () => {
  const [l, t, r] = spots(AT, NAME_W, DOT)[0];
  const near = clearing([], [[l, t - NAME.pad / 2 - 30, r, t - NAME.pad / 2]]);
  assert.notEqual(choose(AT, NAME_W, DOT, near, null), 0);
});

test('прежнее место держится, пока оно чистое, даже если освободилось лучшее', () => {
  const near = clearing();
  assert.equal(choose(AT, NAME_W, DOT, near, 1), 1);
  const wall = clearing([[[400, 300], [400, 700]]]);
  assert.notEqual(choose(AT, NAME_W, DOT, wall, 1), 1, 'занятое место бросают');
  assert.equal(choose(AT, NAME_W, DOT, near, 9), 0, 'освободилось ближнее — имя возвращается вплотную, без выноски');
});

test('идущая точка: имя перетекает на новое место — старое гаснет, новое проступает, и кадр один и тот же в любом порядке', () => {
  const fps = 25;
  /** @type {(frame: number) => import('../page/views/names.js').Mover[]} */
  const movers = (frame) => [{ name: 'ann', at: [500 + Math.min(frame, 35) * 10, 500], width: NAME_W }];
  const fixed = clearing([[[900, 0], [900, 1080]]]);
  const first = namer(movers, DOT, fixed, fps);
  const second = namer(movers, DOT, fixed, fps);
  const late = first(40);
  for (let f = 0; f <= 40; f++) second(f);
  assert.deepEqual(second(40), late);
  const fade = Math.round(NAME.move_s * fps);
  const switched = Array.from({ length: 40 }, (_, f) => f).find((f) => (first(f).get('ann') ?? []).length === 2);
  assert.ok(switched !== undefined, 'у стены имя меняет место');
  const [old, fresh] = first(switched + 1).get('ann') ?? [];
  assert.ok(old.alpha > 0 && old.alpha < 1 && fresh.alpha > 0 && Math.abs(old.alpha + fresh.alpha - 1) < 1e-9);
  const after = first(switched + fade).get('ann') ?? [];
  assert.equal(after.length, 1);
  assert.equal(after[0].alpha, 1);
  const end = first(40).get('ann')?.at(-1);
  assert.ok(end && end.box[2] <= 500 + 35 * 10, 'у стены справа имя уже слева от точки');
  for (let f = 0; f <= 40; f++) {
    const at = movers(f)[0].at;
    for (const { box, leader } of first(f).get('ann') ?? []) {
      assert.ok(at && cost(box, leader, fixed).walls === 0, `кадр ${f}: имя уходит заранее и гаснет, не задев стены`);
    }
  }
});

test('быстрая точка мимо надписей: видимое имя ни в одном кадре не лежит на надписи, и яркость места не скачет', () => {
  const fps = 30;
  const fade = Math.round(NAME.move_s * fps);
  /** @type {(frame: number) => import('../page/views/names.js').Mover[]} */
  const movers = (frame) => [{ name: 'ann', at: [500, 200 + frame * 22], width: NAME_W }];
  const fixed = clearing([], [[530, 400, 700, 440], [300, 560, 480, 600], [530, 700, 700, 740]]);
  const named = namer(movers, DOT, fixed, fps);
  /** @type {Map<string, number>} */
  let was = new Map();
  for (let f = 0; f <= 30; f++) {
    const at = /** @type {[number, number]} */ (movers(f)[0].at);
    const names = named(f).get('ann') ?? [];
    /** @type {Map<string, number>} */
    const now = new Map();
    for (const { box, leader, alpha } of names) {
      assert.equal(cost(box, leader, fixed).covered, 0, `кадр ${f}: имя на надписи`);
      const place = `${box[0] - at[0]},${box[1] - at[1]}`;
      now.set(place, alpha);
      if (names.length > 1) assert.ok(alpha <= (was.get(place) ?? 0) + 1.5 / fade + 1e-9, `кадр ${f}: место ${place} вспыхнуло`);
    }
    was = now;
  }
});

test('яркость мест: нынешнее проступает, прочие гаснут по шагу, задетое снимается сразу, одно — целиком', () => {
  const fade = 4;
  assert.deepEqual([...fading(new Map(), 2, fade, () => false, true)], [[2, 1]], 'точка появилась — имя сразу целиком');
  const swap = fading(new Map([[0, 1]]), 2, fade, () => false, false);
  assert.deepEqual([...swap], [[0, 0.75], [2, 0.25]], 'нынешнее — последним, поверх');
  const back = fading(new Map([[0, 0.25], [2, 0.75]]), 0, fade, () => false, false);
  assert.deepEqual([...back], [[2, 0.5], [0, 0.5]], 'вернулось на прежнее место — проступает оттуда, где было, а не вспыхивает');
  assert.deepEqual([...fading(new Map([[0, 0.5], [2, 0.5]]), 2, fade, (place) => place === 0, false)], [[2, 0.75]], 'задетое снято, оставшееся проступает дальше');
  assert.deepEqual([...fading(new Map([[0, 0.25], [2, 0.75]]), 2, fade, () => false, false)], [[2, 1]], 'догасшее уходит');
  assert.deepEqual([...fading(new Map([[2, 1]]), null, fade, () => false, false)], [[2, 0.75]], 'имя не нужно — гаснет');
  assert.deepEqual([...fading(new Map(), 2, fade, () => false, false)], [[2, 0.25]], 'погасшее имя проступает, а не вспыхивает');
});

test('выноска через надпись — тоже задетое', () => {
  const box = /** @type {[number, number, number, number]} */ ([700, 481, 850, 519]);
  const leader = leaderOf(AT, box, DOT);
  assert.ok(leader);
  assert.equal(cost(box, leader, clearing()).covered, 0);
  assert.ok(cost(box, leader, clearing([], [[600, 490, 620, 510]])).covered > 0);
});

test('две точки рядом: имя второй не ложится на первую и её имя', () => {
  /** @type {(frame: number) => import('../page/views/names.js').Mover[]} */
  const movers = () => [{ name: 'ann', at: [500, 500], width: NAME_W }, { name: 'ben', at: [500, 540], width: NAME_W }];
  const named = namer(movers, DOT, clearing(), 25)(0);
  assert.equal(named.get('ann')?.length, 1, 'стоящая точка — имя на месте, одно');
  const [ann, ben] = [named.get('ann')?.at(-1), named.get('ben')?.at(-1)];
  assert.ok(ann && ben);
  const hit = (/** @type {number[]} */ a, /** @type {number[]} */ b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
  assert.ok(!hit(ann.box, ben.box));
  assert.ok(!hit(ben.box, [500 - DOT.r, 500 - DOT.r, 500 + DOT.r, 500 + DOT.r]));
});

test('точка у себя в комнате: имя гаснет, вышла — проступает снова', () => {
  const fps = 30;
  const fade = Math.round(NAME.move_s * fps);
  /** @type {(frame: number) => import('../page/views/names.js').Mover[]} */
  const movers = (frame) => [{ name: 'ann', at: [500, 500], width: NAME_W, quiet: frame >= 10 && frame < 30 }];
  const named = namer(movers, DOT, clearing(), fps);
  assert.equal(named(9).get('ann')?.[0].alpha, 1);
  const alphas = Array.from({ length: 50 }, (_, f) => named(f).get('ann')?.[0]?.alpha ?? 0);
  assert.ok(alphas[10] < 1 && alphas[10] > 0, 'гаснет, а не пропадает');
  assert.equal(alphas[10 + fade], 0, 'за время перетекания погасло');
  assert.ok(alphas[30] > 0 && alphas[30] < 1, 'проступает, а не вспыхивает');
  assert.equal(alphas[30 + fade - 1], 1);
});

test('у себя — точка в комнате, подписанной её именем; в чужой комнате и в коридоре имя нужно', () => {
  /** @type {Pick<import('../page/types.js').HouseView, 'rooms' | 'labels'>} */
  const view = {
    rooms: [{ floor: 'first', box: [0, 0, 10, 10] }, { floor: 'first', box: [10, 0, 10, 10] }, { floor: 'ground', box: [0, 0, 10, 10] }],
    labels: [{ floor: 'first', at: [5, 5], text: 'The skier' }, { floor: 'first', at: [15, 5], text: 'The sister' }, { floor: 'ground', at: [5, 5], text: 'Bar' }],
  };
  const skier = { name: 'skier', label: 'The skier', at: null };
  assert.ok(home(skier, view, { floor: 'first', at: [3, 8] }));
  assert.ok(!home(skier, view, { floor: 'first', at: [13, 8] }), 'в чужой комнате');
  assert.ok(!home(skier, view, { floor: 'ground', at: [3, 8] }), 'на другом этаже под тем же местом');
  assert.ok(!home(skier, view, { floor: 'first', at: [25, 8] }), 'вне комнат');
});

test('красный овал обводит и точку, и её имя, где бы оно ни лежало', () => {
  for (const box of spots(AT, NAME_W, DOT)) {
    const [cx, cy, rx, ry] = ringAround(AT, box);
    for (const [x, y] of [[box[0], box[1]], [box[2], box[3]], [box[0], box[3]], [box[2], box[1]], AT]) {
      assert.ok(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1 + 1e-9);
    }
  }
  const [cx, cy, rx, ry] = ringAround(AT, null);
  assert.deepEqual([cx, cy], AT, 'без имени — вокруг одной точки');
  assert.ok(rx > DOT.r && rx === ry);
});

test('препятствия плана: стены без проёмов, подписи серединой в своей точке, граница — место плана', () => {
  const view = {
    ...FLOORS,
    cards: [],
    doors: [{ floor: 'ground', line: /** @type {[[number, number], [number, number]]} */ ([[0, 10], [0, 14]]) }],
    things: [{ name: 'vase', floor: 'first', at: /** @type {[number, number]} */ ([5, 5]), kind: /** @type {'vase'} */ ('vase') }],
  };
  const plan = house(view);
  const near = obstacles(view, plan, (text, size) => text.length * size * 0.5);
  assert.equal(near.walls.length, 9, 'у нижнего этажа левая стена разорвана дверью');
  const [x, y] = screen(plan, 'ground', [10, 39.5]);
  assert.ok(near.boxes.some(([l, t, r, b]) => Math.abs((l + r) / 2 - x) < 1e-9 && Math.abs((t + b) / 2 - y) < 1e-9));
  assert.deepEqual(near.bounds, [WIDE.x, WIDE.y, WIDE.x + WIDE.width, WIDE.y + WIDE.height]);
});

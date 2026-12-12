// Расчёты страницы: наезд, вспышка, строки описи. Сами рисунки смотрят глазами.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { eye } from '../page/evidence/evidence.js';
import { MOST_FACES, ovals } from '../page/drawing.js';
import { passed, random } from '../page/kit.js';
import { wrap } from '../page/views/card.js';
import { current, layout, strokes } from '../page/views/inventory.js';
import { darkness, framing, light } from '../page/views/picture.js';
import { noise } from '../page/weather.js';

/** @import { Event, InventoryLine } from '../page/types.js' */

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

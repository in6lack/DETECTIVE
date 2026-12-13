// Кадр страницы: серия рисует 1920 × 1080, загадка — 1080 × 1920. Свой файл: кадр — общее состояние модуля, а node --test
// гоняет каждый файл отдельным процессом.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { H, W, setFrame } from '../page/kit.js';
import { layoutCaption } from '../page/views/picture.js';

const measure = (/** @type {string} */ text, /** @type {number} */ size) => text.length * size * 0.5;

test('кадр задаёт задание, один на страницу; надпись рубрики — по середине вертикального кадра', () => {
  assert.deepEqual([W, H], [1920, 1080], 'до задания — кадр серии');
  setFrame(1080, 1920);
  assert.deepEqual([W, H], [1080, 1920]);
  setFrame(1080, 1920);
  assert.throws(() => setFrame(1920, 1080), /один формат на страницу/);

  const caption = layoutCaption("Kira's Snapshot", 64, measure);
  assert.equal(caption.x, 540);
  assert.equal(caption.y, 1920 * 0.2);
  assert.ok(measure(caption.text, caption.size) <= 1080 * 0.64);
  assert.throws(() => layoutCaption('A caption far too long for the width of a phone', 64, measure), /мельче 64/);
});

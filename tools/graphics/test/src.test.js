// Задания, файлы и сервер отрисовщика.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { fromDataUrl, isSoftware, pending, save } from '../src/jobs.js';
import { resolve } from '../src/server.js';

/** @import { CardView, Job } from '../page/types.js' */

/** @type {CardView} */
const VIEW = { kind: 'card', heading: '', about: '', must: [], never: [], length: 30, reveal: 10, events: [] };
const FRAME = { width: 1920, height: 1080, fps: 30, quality: 0.9 };
const temporary = () => fs.mkdtempSync(path.join(os.tmpdir(), 'detective-'));

test('готовые кадры второй раз не рисуются', () => {
  const root = temporary();
  save(path.join(root, 'a/0.jpg'), Buffer.from('jpg'));
  /** @type {Job} */
  const job = {
    frame: FRAME,
    shots: [
      { label: '1.1', view: VIEW, stills: [{ frame: 0, file: 'a/0.jpg' }] },
      { label: '1.2', view: VIEW, stills: [{ frame: 0, file: 'a/0.jpg' }, { frame: 9, file: 'a/9.jpg' }] },
    ],
  };
  assert.deepEqual(pending(job, root), [{ label: '1.2', view: VIEW, stills: [{ frame: 9, file: 'a/9.jpg' }] }]);
});

test('оборванный кадр готовым не считается', () => {
  const root = temporary();
  fs.writeFileSync(path.join(root, '.0.jpg.7.tmp'), 'half'); // запись оборвалась до переименования
  /** @type {Job} */
  const job = { frame: FRAME, shots: [{ label: '1.1', view: VIEW, stills: [{ frame: 0, file: '0.jpg' }] }] };
  assert.equal(pending(job, root).length, 1);

  save(path.join(root, '0.jpg'), Buffer.from('whole'));
  assert.equal(pending(job, root).length, 0);
});

test('кадр берётся из ответа страницы, а без кадра — отказ', () => {
  assert.equal(fromDataUrl('data:image/jpeg;base64,anBn').toString(), 'jpg');
  assert.throws(() => fromDataUrl(''), /не отдала кадр/);
  assert.throws(() => fromDataUrl('data:,'), /не отдала кадр/);
});

test('отличает видеокарту от процессора', () => {
  assert.equal(isSoftware('ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)'), false);
  assert.equal(isSoftware('ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader driver)'), true);
  assert.equal(isSoftware('ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11)'), true);
  assert.equal(isSoftware(''), true);
});

test('страница видит только своё и готовое, но не секреты', () => {
  const root = path.resolve('/project');
  assert.equal(resolve(root, '/out/c/a.png?x=1'), path.join(root, 'out/c/a.png'));
  assert.equal(resolve(root, '/tools/graphics/page/%6bit.js'), path.join(root, 'tools/graphics/page/kit.js'));
  for (const url of ['/secrets/elevenlabs.env', '/out/../secrets/a', '/out/%2e%2e/secrets/a', '/tools/config.yaml', '/']) {
    assert.equal(resolve(root, url), null, url);
  }
});

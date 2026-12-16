// Задания, файлы и сервер отрисовщика.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { execFileSync } from 'node:child_process';
import { openClip } from '../src/clip.js';
import { watchGl } from '../src/guard.js';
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
    encode: [],
    shots: [
      { label: '1.1', view: VIEW, stills: [{ frame: 0, file: 'a/0.jpg' }], clip: null },
      { label: '1.2', view: VIEW, stills: [{ frame: 0, file: 'a/0.jpg' }, { frame: 9, file: 'a/9.jpg' }], clip: null },
    ],
  };
  assert.deepEqual(pending(job, root), [
    { label: '1.2', view: VIEW, stills: [{ frame: 9, file: 'a/9.jpg' }], clip: null },
  ]);
});

test('оборванный кадр готовым не считается', () => {
  const root = temporary();
  fs.writeFileSync(path.join(root, '.0.jpg.7.tmp'), 'half'); // запись оборвалась до переименования
  /** @type {Job} */
  const job = {
    frame: FRAME,
    encode: [],
    shots: [{ label: '1.1', view: VIEW, stills: [{ frame: 0, file: '0.jpg' }], clip: null }],
  };
  assert.equal(pending(job, root).length, 1);

  save(path.join(root, '0.jpg'), Buffer.from('whole'));
  assert.equal(pending(job, root).length, 0);
});

test('готовый ролик второй раз не рисуется', () => {
  const root = temporary();
  save(path.join(root, 'a/clip-1.mp4'), Buffer.from('mp4'));
  /** @type {Job} */
  const job = {
    frame: FRAME,
    encode: [],
    shots: [
      { label: '1.1', view: VIEW, stills: [], clip: 'a/clip-1.mp4' },
      { label: '1.2', view: VIEW, stills: [], clip: 'b/clip-1.mp4' },
    ],
  };
  assert.deepEqual(
    pending(job, root).map((shot) => shot.label),
    ['1.2'],
  );
});

/** Кадр JPEG ровного цвета. */
const still = () =>
  execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=64x36', '-frames:v', '1', '-f', 'mjpeg', '-']);
const ENCODE = ['-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p'];

test('ролик получает все кадры плана и появляется, только когда записан', async () => {
  const file = path.join(temporary(), 'a', 'clip.mp4');
  const clip = openClip(file, 30, ENCODE);
  for (let i = 0; i < 7; i++) await clip.write(still());
  assert.equal(fs.existsSync(file), false);
  await clip.finish();
  const told = execFileSync('ffprobe', ['-v', 'error', '-count_frames', '-show_entries', 'stream=nb_read_frames',
    '-of', 'csv=p=0', file]);
  assert.equal(told.toString().trim(), '7');
});

test('оборванный и отвергнутый ролики не оставляют файлов', async () => {
  const folder = temporary();
  const broken = openClip(path.join(folder, 'broken.mp4'), 30, ENCODE);
  await broken.write(still());
  await broken.abort();

  const refused = openClip(path.join(folder, 'refused.mp4'), 30, ['-c:v', 'no-such-codec']);
  await refused.write(still());
  await assert.rejects(refused.finish(), /ffmpeg: .*no-such-codec/);
  assert.deepEqual(fs.readdirSync(folder), []);
});

test('битый кадр — отказ, а не ролик короче плана', async () => {
  const folder = temporary();
  const clip = openClip(path.join(folder, 'clip.mp4'), 30, ENCODE);
  await clip.write(still());
  await clip.write(Buffer.from([0xff, 0xd8, 0xff, 0xd9]));
  await clip.write(still());
  await assert.rejects(clip.finish(), /кадров 1, а нарисовано 3/);
  assert.deepEqual(fs.readdirSync(folder), []);
});

test('потеря видеокарты видна, какой бы холст её ни потерял', () => {
  const contexts = [{ isContextLost: () => false }, { isContextLost: () => false }];
  const proto = { getContext: (/** @type {string} */ kind) => (kind === '2d' ? {} : contexts.shift()) };
  /** @type {{ lostGl?: () => boolean }} */
  const on = {};
  watchGl(proto, on);
  assert.equal(on.lostGl?.(), false);
  proto.getContext('2d');
  const [first, second] = [proto.getContext('webgl2'), proto.getContext('webgl2')];
  assert.ok(first && second);
  assert.equal(on.lostGl?.(), false);
  /** @type {any} */ (second).isContextLost = () => true;
  assert.equal(on.lostGl?.(), true);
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

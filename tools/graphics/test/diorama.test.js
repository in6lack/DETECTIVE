// Диорама загадки без видеокарты: ход камеры — по общей с Python таблице, «миниатюра», следы, повторяемость предметов
// и освобождение сцены. Предметы строятся из stage.json — сцены, которую собрал Python (tools/tests/test_diorama.py
// сверяет её с test/scene.yaml): так проверяется договор между ними.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import * as THREE from 'three';
import { cameraAt } from '../page/diorama/move.js';
import { softness } from '../page/diorama/look.js';
import { steps } from '../page/diorama/kinds/prints.js';
import { owned } from '../page/diorama/stage.js';

/** @import { Camera, Pose, Thing } from '../page/types.js' */
/** @import { Kit } from '../page/diorama/common.js' */

const read = (/** @type {string} */ name) => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'));
/** @type {{ cases: { camera: Camera, frame: number, pose: Pose }[] }} */
const MOVE = read('./move.json');
/** @type {{ objects: Thing[] }} */
const STAGE = read('./stage.json');
const CLOSE = 1e-9;
const MAPS = ['map', 'emissiveMap', 'alphaMap', 'roughnessMap', 'metalnessMap', 'normalMap', 'bumpMap']; // текстуры материала

/** Холст без браузера: рисование на нём ничего не делает. */
function canvas(/** @type {number} */ width, /** @type {number} */ height) {
  const nothing = new Proxy({}, { get: () => () => ({ width: 0 }) });
  return /** @type {HTMLCanvasElement} */ (/** @type {unknown} */ ({ width, height, getContext: () => nothing }));
}

/** @type {Kit} */
const KIT = { warm: new THREE.Color('#ffd9a0'), lying: true, night: true, canvas };

/** @param {Thing} thing */
async function build(thing) {
  /** @type {{ build: (thing: Thing, kit: Kit) => THREE.Object3D }} */
  const library = await import(`../page/diorama/kinds/${thing.kind}.js`);
  return library.build(thing, KIT);
}

/** Всё, из чего предмет состоит: вершины и места копий. @param {THREE.Object3D} root */
function shape(root) {
  /** @type {number[][]} */
  const out = [];
  root.traverse((object) => {
    if (object instanceof THREE.Mesh || object instanceof THREE.Points) {
      out.push([...object.geometry.getAttribute('position').array], [...object.matrix.elements]);
      if (object instanceof THREE.InstancedMesh) out.push([...object.instanceMatrix.array]);
    }
  });
  return out;
}

test('камера идёт по общей с move.py таблице и после settle стоит', () => {
  assert.ok(MOVE.cases.length > 5);
  for (const { camera, frame, pose } of MOVE.cases) {
    const got = cameraAt(camera, frame);
    const flat = (/** @type {Pose} */ p) => [...p.at, ...p.look, p.fov];
    flat(got).forEach((value, i) => assert.ok(Math.abs(value - flat(pose)[i]) < CLOSE, `кадр ${frame}: ${flat(got)}`));
  }
});

test('«миниатюра»: резко у фокуса и в полосе band[0], полностью размыто дальше band[1], между — плавно', () => {
  const view = { focus: 0.55, band: /** @type {[number, number]} */ ([0.14, 0.42]) };
  assert.equal(softness(view, 0.55), 0);
  assert.equal(softness(view, 0.55 + 0.14), 0);
  assert.equal(softness(view, 0.55 - 0.42), 1);
  assert.equal(softness(view, 1), 1);
  let before = 0;
  for (let y = 0.55; y <= 1; y += 0.01) {
    const now = softness(view, y);
    assert.ok(now >= before, `размытие растёт от фокуса: ${y}`);
    before = now;
  }
});

test('следы: шаг за шагом по ломаной, ступни по очереди слева и справа, поворот не сбивает шага', () => {
  const still = () => 0.5; // без сбивки
  const straight = steps([[0, 0], [2, 0]], 0.5, 0.1, still);
  assert.deepEqual(
    straight.map(([x, z]) => [Number(x.toFixed(9)), Number(z.toFixed(9))]),
    [[0.25, -0.1], [0.75, 0.1], [1.25, -0.1], [1.75, 0.1]],
  );
  const turning = steps([[0, 0], [1, 0], [1, 1]], 0.5, 0, still);
  assert.deepEqual(turning.map(([x, z]) => [Number(x.toFixed(9)), Number(z.toFixed(9))]), [[0.25, 0], [0.75, 0], [1, 0.25], [1, 0.75]]);
  assert.equal(turning[2][2], Math.PI / 2, 'после поворота ступня смотрит вдоль нового отрезка');
});

test('каждый вид предмета строится из того, что собрал Python, и одинаково при каждой сборке', async () => {
  const kinds = new Set(STAGE.objects.map((thing) => thing.kind));
  assert.equal(kinds.size, 14, 'в образце все виды, кроме фигурки');
  for (const thing of STAGE.objects) {
    const first = shape(await build(thing));
    assert.ok(first.length > 0, `${thing.id}: пустой предмет`);
    assert.deepEqual(shape(await build(thing)), first, `${thing.id}: вторая сборка не та же`);
  }
});

test('освобождение сцены отдаёт всё: геометрии, материалы, текстуры, свет', async () => {
  const world = new THREE.Scene();
  for (const thing of STAGE.objects) world.add(await build(thing));
  world.add(new THREE.DirectionalLight());
  /** @type {Set<{ dispose: () => void }>} */
  const taken = new Set();
  world.traverse((object) => {
    if (object instanceof THREE.Light) taken.add(object);
    if (!(object instanceof THREE.Mesh || object instanceof THREE.Points)) return;
    taken.add(object.geometry);
    for (const material of [object.material].flat()) {
      taken.add(material);
      for (const key of MAPS) {
        const map = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (material))[key];
        if (map instanceof THREE.Texture) taken.add(map);
      }
    }
  });
  assert.ok([...taken].some((thing) => thing instanceof THREE.Texture), 'у вывески есть текстура');
  const freed = new Set();
  for (const thing of taken) {
    const dispose = thing.dispose.bind(thing);
    thing.dispose = () => {
      freed.add(thing);
      dispose();
    };
  }
  for (const thing of owned(world)) thing.dispose();
  assert.deepEqual([...taken].filter((thing) => !freed.has(thing)), []);
});

/**
 * Поле точек: предмет и нормаль каждой точки по её месту.
 * @param {number} size
 * @param {(x: number, y: number) => [number, [number, number, number]]} at
 */
function field(size, at) {
  const ids = new Uint32Array(size * size);
  const normals = new Uint8ClampedArray(size * size * 4);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      const [id, normal] = at(x, y);
      ids[y * size + x] = id;
      normals.set([...normal.map((n) => Math.round((n + 1) * 127.5)), 255], 4 * (y * size + x));
    }
  return { ids, normals };
}

/** Столбцы, где в строке y есть тушь. @param {Float32Array} ink @param {number} size @param {number} y */
const inkedColumns = (ink, size, y) => [...ink.slice(y * size, (y + 1) * size)].flatMap((k, x) => (k > 0 ? [x] : []));

test('контур комикса: линия толщиной line_px там, где кончается предмет или ломается грань, и больше нигде', async () => {
  const { FLAKE, contour } = await import('../page/diorama/comic.js');
  const size = 24;
  const look = { line_px: 3, crease: 45 };
  const flat = /** @type {[number, number, number]} */ ([0, 0, 1]);
  const line = new Float32Array(size * size);

  contour(field(size, (x) => [x < 12 ? 1 : 2, flat]).ids, field(size, () => [1, flat]).normals, size, size, look, line);
  assert.deepEqual(inkedColumns(line, size, 5), [10, 11, 12], 'другой предмет — линия');

  const turn = /** @param {number} degrees */ (degrees) => {
    const r = (degrees * Math.PI) / 180;
    return field(size, (x) => [1, x < 12 ? flat : [Math.sin(r), 0, Math.cos(r)]]);
  };
  const sharp = turn(90);
  contour(sharp.ids, sharp.normals, size, size, look, line);
  assert.deepEqual(inkedColumns(line, size, 5), [10, 11, 12], 'грань повёрнута круче crease — линия');
  const soft = turn(30);
  contour(soft.ids, soft.normals, size, size, look, line);
  assert.equal(line.reduce((a, b) => a + b, 0), 0, 'пологая грань — без линии');

  const snow = field(size, (x, y) => [y === 5 && x === 6 ? FLAKE : 1, flat]);
  contour(snow.ids, snow.normals, size, size, look, line);
  assert.equal(line.reduce((a, b) => a + b, 0), 0, 'хлопок снега контура не даёт');
});

test('пятна комикса: тушь темнее black, бумага светлее white, ровная заливка grey между ними', async () => {
  const { spots } = await import('../page/diorama/comic.js');
  const look = { black: 0.1, white: 0.45, grey: 0.45 };
  const ink = new Float32Array(4);
  spots(new Float32Array([0.05, 0.2, 0.4, 0.6]), look, ink);
  assert.deepEqual([...ink], [1, 0.45, 0.45, 0].map(Math.fround));
});

test('кадр комикса: края сглажены, по туше контур — бумагой, разрешённое красное — красным, хлопок — бумага', async () => {
  const { FLAKE, KEPT, blur, makeInker } = await import('../page/diorama/comic.js');
  const size = 24;
  const look = /** @type {import('../page/types.js').ComicLook} */ (
    /** @type {unknown} */ ({ line_px: 3, crease: 45, soften_px: 2, black: 0.1, white: 0.45, grey: 0.45 })
  );
  const inker = makeInker(look, size, size);
  /** @param {(i: number) => number} byte */
  const rgba = (byte) => Uint8ClampedArray.from({ length: size * size * 4 }, (_, i) => byte(i));
  const faces = rgba((i) => (i % 4 === 2 || i % 4 === 3 ? 255 : 128)); // нормаль на камеру
  const dark = rgba((i) => (i % 4 === 3 ? 255 : 10));
  const light = rgba((i) => (i % 4 === 3 ? 255 : 250));
  const ids = new Uint32Array(size * size).fill(7);
  const at = (/** @type {number} */ x, /** @type {number} */ y) => y * size + x;

  assert.ok(inker(dark, ids, faces).ink.every((k) => k === 1), 'тёмное ровное поле — сплошная тушь');
  ids[at(6, 5)] = FLAKE;
  assert.equal(inker(dark, ids, faces).ink[at(6, 5)], 0, 'хлопок — бумага');

  ids.fill(7);
  for (let i = 0; i < ids.length; i++) if (i % size >= 12) ids[i] = 8;
  const day = inker(light, ids, faces).ink;
  assert.ok(day.some((k) => k > 0 && k < 1), 'край линии сглажен');
  assert.equal(day[at(2, 5)], 0, 'вдали от линии светлое — бумага');
  assert.ok(day[at(11, 5)] > 0.5, 'на светлом контур — тушью');
  const night = inker(dark, ids, faces).ink;
  assert.ok(night[at(11, 5)] < 0.5 && night[at(2, 5)] === 1, 'по туше контур — бумагой: чёрное на чёрном видно');

  ids.fill(7);
  for (let y = 6; y < 18; y++) for (let x = 6; x < 18; x++) ids[at(x, y)] = KEPT;
  const tie = inker(dark, ids, faces);
  assert.equal(tie.red[at(12, 12)], 1, 'разрешённое красное — красным');
  assert.equal(tie.ink[at(12, 12)], 0, 'под красным туши нет');
  assert.equal(tie.red[at(2, 2)], 0, 'остальное — без красного');

  const even = new Float32Array(9).fill(0.3);
  blur(even, 3, 3, 1, new Float32Array(9));
  assert.ok(even.every((v) => Math.abs(v - 0.3) < 1e-6), 'ровное поле размытие не меняет');
});

test('секундомер: отсчёт ровно в длину события — полное число в первом кадре, единица в последней секунде, вне — ничего', async () => {
  const { countdown } = await import('../page/diorama/stopwatch.js');
  const timer = { start: 15, end: 315 };
  assert.equal(countdown(14, timer, 30), null);
  assert.equal(countdown(315, timer, 30), null);
  assert.deepEqual(countdown(15, timer, 30), { left: 1, digit: 10 });
  assert.equal(countdown(44, timer, 30)?.digit, 10);
  assert.equal(countdown(45, timer, 30)?.digit, 9);
  assert.equal(countdown(285, timer, 30)?.digit, 1);
  assert.deepEqual(countdown(314, timer, 30), { left: 1 / 300, digit: 1 });
  const digits = new Set();
  for (let f = 15; f < 315; f++) digits.add(countdown(f, timer, 30)?.digit);
  assert.deepEqual([...digits], [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]);
});

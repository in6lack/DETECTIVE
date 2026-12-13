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

test('растр комикса: доля туши в клетке — тон, тушь и бумага по порогам, края без лесенки', async () => {
  const { inked, screen, tone } = await import('../page/diorama/comic.js');
  const look = { black: 0.1, white: 0.8 };
  assert.deepEqual([tone(0.05, look), tone(0.9, look), tone(0.45, look)], [1, 0, 0.5]);
  const cell = 9;
  const size = cell * 20;
  const grid = screen(size, size, cell, 45);
  for (const wanted of [0.1, 0.3, 0.5, 0.7, 0.9]) {
    let sum = 0;
    for (let i = 0; i < grid.node.length; i++) sum += inked(wanted, grid.node[i], grid.gap[i], cell);
    assert.ok(Math.abs(sum / grid.node.length - wanted) < 0.05, `тон ${wanted}: туши ${(sum / grid.node.length).toFixed(3)}`);
  }
  assert.equal(inked(0, 0, cell, cell), 0, 'бумага — без точек');
  assert.equal(inked(1, cell, 0, cell), 1, 'тушь — сплошь');
  const edge = [...grid.node].map((node, i) => inked(0.3, node, grid.gap[i], cell)).filter((k) => k > 0 && k < 1);
  assert.ok(edge.length > 0, 'край точки сглажен');
});

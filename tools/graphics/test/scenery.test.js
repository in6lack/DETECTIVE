// Сцена загадки без видеокарты: ход камеры — по общей с Python таблице, следы, повторяемость предметов
// и освобождение сцены. Предметы строятся из stage.json и stage-wet.json — картинок, которые собрал Python
// (tools/tests/test_scenery.py сверяет их с test/scene.yaml): так проверяется договор между ними.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import * as THREE from 'three';
import { cameraAt } from '../page/scenery/move.js';
import { steps } from '../page/scenery/kinds/prints.js';
import { bounds, owned, place } from '../page/scenery/stage.js';

/** @import { Camera, Pose, Thing } from '../page/types.js' */
/** @import { Kit } from '../page/scenery/common.js' */

const read = (/** @type {string} */ name) => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'));
/** @type {{ cases: { camera: Camera, frame: number, pose: Pose }[] }} */
const MOVE = read('./move.json');
/** @type {{ objects: Thing[] }} */
const STAGE = read('./stage.json');
/** @type {{ objects: Thing[], wet: { darken: number, shine: number }, rain: import('../page/types.js').Rain }} */
const WET = read('./stage-wet.json'); // мокрая картинка образца: в ней видно сухое место
const CLOSE = 1e-9;
const MAPS = ['map', 'emissiveMap', 'alphaMap', 'roughnessMap', 'metalnessMap', 'normalMap', 'bumpMap']; // текстуры материала

/** Холст без браузера: рисование на нём ничего не делает. */
function canvas(/** @type {number} */ width, /** @type {number} */ height) {
  const nothing = new Proxy({}, { get: () => () => ({ width: 0 }) });
  return /** @type {HTMLCanvasElement} */ (/** @type {unknown} */ ({ width, height, getContext: () => nothing }));
}

/** @type {Kit} */
const KIT = { warm: new THREE.Color('#ffd9a0'), lying: true, night: true, wet: null, canvas };
/** @type {Kit} */
const WET_KIT = { ...KIT, lying: false, night: false, wet: WET.wet };
/** Оба образца, каждый со своим набором: ночная картинка со снегом и мокрая. */
const SAMPLES = /** @type {const} */ ([[STAGE, KIT], [WET, WET_KIT]]);

/** @param {Thing} thing @param {Kit} [kit] */
async function build(thing, kit = KIT) {
  /** @type {{ build: (thing: Thing, kit: Kit) => THREE.Object3D }} */
  const library = await import(`../page/scenery/kinds/${thing.kind}.js`);
  return library.build(thing, kit);
}

/** Материалы предмета. @param {THREE.Object3D} root */
function materials(root) {
  /** @type {THREE.MeshStandardMaterial[]} */
  const out = [];
  root.traverse((object) => {
    if (object instanceof THREE.Mesh) out.push(...[object.material].flat());
  });
  return out;
}

/** Серый тон tone так, как его записывает grey(). @param {number} tone */
const toned = (tone) => new THREE.Color().setRGB(tone, tone, tone, THREE.SRGBColorSpace).getHex();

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
  const kinds = new Set([...STAGE.objects, ...WET.objects].map((thing) => thing.kind));
  assert.equal(kinds.size, 20, 'в образцах все виды, кроме фигурки');
  for (const [stage, kit] of SAMPLES)
    for (const thing of stage.objects) {
      const first = shape(await build(thing, kit));
      assert.ok(first.length > 0, `${thing.id}: пустой предмет`);
      assert.deepEqual(shape(await build(thing, kit)), first, `${thing.id}: вторая сборка не та же`);
    }
});

test('предмет той стороны улицы стоит там, где его видит Python: отражён по z в плоскости front', async () => {
  const thing = /** @type {Thing} */ (STAGE.objects.find((one) => one.across));
  const front = /** @type {number} */ (thing.front);
  const built = place(await build(thing), thing);
  built.updateMatrixWorld(true);
  const drawn = new THREE.Box3().setFromObject(built);
  const told = bounds([thing]);
  assert.ok(drawn.min.z > front - 0.2 && drawn.max.z <= front + 1e-9, `окно выступает к улице: ${drawn.min.z}…${drawn.max.z}`);
  for (const axis of /** @type {const} */ (['x', 'z'])) { // по высоте рисунок выше габаритов на снег уступов
    assert.ok(Math.abs(drawn.min[axis] - told.min[axis]) < 1e-6 && Math.abs(drawn.max[axis] - told.max[axis]) < 1e-6, axis);
  }
});

test('рисунок предмета не выходит за габариты, по которым Python проверяет камеру и обводку', async () => {
  const outside = [];
  for (const [stage, kit] of SAMPLES)
    for (const thing of stage.objects) {
      const built = place(await build(thing, kit), thing);
      built.updateMatrixWorld(true);
      const drawn = new THREE.Box3().setFromObject(built, true); // по вершинам: повёрнутая шапка не раздувает охват
      const told = bounds([thing]);
      for (const axis of /** @type {const} */ (['x', 'z'])) // по высоте рисунок выше габаритов на снег уступов
        if (drawn.min[axis] < told.min[axis] - 1e-6 || drawn.max[axis] > told.max[axis] + 1e-6)
          outside.push(`${thing.id}: по ${axis} ${drawn.min[axis]}…${drawn.max[axis]}, габариты ${told.min[axis]}…${told.max[axis]}`);
      if (drawn.min.y < told.min.y - 1e-6) outside.push(`${thing.id}: ниже габаритов`);
    }
  assert.deepEqual(outside, []);
});

test('мокрая земля: мостовая, тротуар и бордюр темнее в darken раз и блестят; без мокрого — прежние', async () => {
  const { darken } = WET.wet;
  for (const kind of ['pavement', 'kerb', 'road']) {
    const thing = /** @type {Thing} */ (WET.objects.find((one) => one.kind === kind));
    const [dry] = materials(await build(thing, { ...WET_KIT, wet: null }));
    const [wet] = materials(await build(thing, WET_KIT));
    assert.equal(wet.color.getHex(), toned(Number(thing.tone) * darken), `${kind}: тон мокрого`);
    assert.ok(wet.roughness < dry.roughness, `${kind}: мокрое блестит`);
    assert.equal(dry.color.getHex(), toned(Number(thing.tone)), `${kind}: сухое — своего тона`);
    assert.deepEqual([dry.roughness, dry.metalness], [1, 0], `${kind}: сухое матовое, как до мокрого`);
  }
});

/** Габарит части name построенного предмета: меш с этим именем. @param {THREE.Object3D} root @param {string} name */
function drawnPart(root, name) {
  const mesh = root.getObjectByName(name);
  assert.ok(mesh, `нет части ${name}`);
  root.updateMatrixWorld(true);
  return new THREE.Box3().setFromObject(mesh, true);
}

/** Совпадает ли нарисованное с габаритом части. @param {THREE.Box3} drawn @param {number[]} box */
const fills = (drawn, box) => [...drawn.min.toArray(), ...drawn.max.toArray()].every((v, i) => Math.abs(v - box[i]) < 1e-6);

test('машина и велосипед: колёса, крылья, фары и запасное колесо стоят ровно в своих габаритах при любом повороте', async () => {
  const vehicles = STAGE.objects.filter((thing) => thing.kind === 'car' || thing.kind === 'bicycle');
  assert.deepEqual(vehicles.map((thing) => thing.turn), [90, 270, 180], 'образец поворачивает их по-разному');
  for (const thing of vehicles) {
    const built = await build(thing);
    const round = Object.keys(thing.parts).filter((name) => /^(wheel|wing|lamp|spare)/.test(name));
    assert.ok(round.length >= 2, thing.id);
    for (const name of round) assert.ok(fills(drawnPart(built, name), thing.parts[name]), `${thing.id}: ${name} не в габарите`);
  }
});

test('запасное колесо: в чехле — тоном чехла, без чехла — шиной тушью', async () => {
  const { INK } = await import('../page/scenery/common.js');
  const morris = /** @type {Thing} */ (STAGE.objects.find((thing) => thing.id === 'morris'));
  const cab = /** @type {Thing} */ (STAGE.objects.find((thing) => thing.id === 'cab'));
  const tone = async (/** @type {Thing} */ thing) => {
    const spare = /** @type {THREE.Mesh} */ ((await build(thing)).getObjectByName('spare'));
    return /** @type {THREE.MeshStandardMaterial} */ (spare.material).color.getHex();
  };
  assert.equal(await tone(morris), toned(Number(morris.spare)));
  assert.equal(cab.spare, null);
  assert.equal(await tone(cab), toned(INK));
});

/** Струи по одной: нижний конец и верхний, округлённые до миллиметра. @param {Float32Array} lines */
const each = (lines) => Array.from({ length: lines.length / 6 }, (_, i) => [...lines.subarray(i * 6, i * 6 + 6)].map((v) => v.toFixed(3)).join(' '));
/** @type {Pose} */
const RAIN_POSE = { at: [2, 1.6, 10], look: [2, 1, 0], fov: 50 };

test('дождь: струи движутся от кадра к кадру и при каждом прогоне те же (US-2.1, US-2.3)', async () => {
  const { streaks } = await import('../page/scenery/rain.js');
  const now = streaks(WET.rain, 0, 3, RAIN_POSE);
  assert.ok(now.length / 6 > 1000, 'дождь густой');
  assert.deepEqual(streaks(WET.rain, 0, 3, RAIN_POSE), now, 'тот же кадр — те же струи');
  const later = new Set(each(streaks(WET.rain, 0, 3 + 1 / 30, RAIN_POSE)));
  assert.ok(each(now).filter((line) => later.has(line)).length < now.length / 6 / 100, 'через кадр струи сдвинулись');
});

test('дождь лежит в мире: камера сдвинулась — струи, видные с обоих мест, на тех же местах', async () => {
  const { streaks } = await import('../page/scenery/rain.js');
  const { reach, cell, clear, length } = WET.rain;
  /** @type {Pose} */
  const moved = { ...RAIN_POSE, at: [RAIN_POSE.at[0] + 1.3, 1.6, 10.7] };
  const there = new Set(each(streaks(WET.rain, 0, 3, moved)));
  const both = each(streaks(WET.rain, 0, 3, RAIN_POSE)).filter((line) => {
    const [x, y, z] = line.split(' ').map(Number);
    const far = (/** @type {Pose} */ p) => Math.hypot(x - p.at[0], y - p.at[1], z - p.at[2]);
    const inside = Math.abs(x - moved.at[0]) < reach - cell && Math.abs(z - moved.at[2]) < reach - cell;
    return inside && far(moved) > clear + length && far(RAIN_POSE) > clear + length;
  });
  assert.ok(both.length > 500);
  assert.deepEqual(both.filter((line) => !there.has(line)), []);
});

test('дождь: струи косые на slant к +x, длиной length, не ближе clear к камере и от низа сцены на height', async () => {
  const { streaks } = await import('../page/scenery/rain.js');
  const { length, slant, clear, height } = WET.rain;
  const lines = streaks(WET.rain, -0.15, 2, RAIN_POSE);
  const angle = (slant * Math.PI) / 180;
  for (let i = 0; i < lines.length; i += 6) {
    const [bx, by, bz, tx, ty, tz] = lines.subarray(i, i + 6);
    assert.ok(Math.abs(bx - tx - length * Math.sin(angle)) < 1e-5 && Math.abs(ty - by - length * Math.cos(angle)) < 1e-5 && bz === tz);
    const middle = Math.hypot((bx + tx) / 2 - RAIN_POSE.at[0], (by + ty) / 2 - RAIN_POSE.at[1], bz - RAIN_POSE.at[2]);
    assert.ok(middle >= clear - 1e-5, 'в упор к камере струй нет');
    assert.ok(by >= -0.15 - 1e-5 && by < -0.15 + height, 'нижний конец — в столбе дождя');
  }
});

test('дождь: струя — полоска толщиной width_px точек кадра на любой дали, повёрнутая к камере, хлопья для комикса', async () => {
  const { rainfall, streaks } = await import('../page/scenery/rain.js');
  const { H } = await import('../page/kit.js');
  const scene = new THREE.Scene();
  const box = new THREE.Box3(new THREE.Vector3(-5, -0.15, -5), new THREE.Vector3(5, 3, 5));
  const { mesh, update } = rainfall(scene, WET.rain, box);
  update(2, RAIN_POSE);
  assert.deepEqual(scene.children, [mesh], 'струи — в сцене');
  assert.equal(mesh.userData.flake, true, 'струи — хлопья: бумага без контура, не предмет');
  const corners = mesh.geometry.getAttribute('position');
  const lines = streaks(WET.rain, -0.15, 2, RAIN_POSE);
  assert.equal(mesh.geometry.drawRange.count, (lines.length / 6) * 6);
  const pixel = (2 * Math.tan(((RAIN_POSE.fov / 2) * Math.PI) / 180)) / H;
  for (let i = 0; i < lines.length / 6; i += 97) {
    const [a, b] = [new THREE.Vector3().fromBufferAttribute(corners, i * 6), new THREE.Vector3().fromBufferAttribute(corners, i * 6 + 1)];
    const axis = new THREE.Vector3(...RAIN_POSE.look).sub(new THREE.Vector3(...RAIN_POSE.at)).normalize();
    const far = Math.abs(a.clone().add(b).multiplyScalar(0.5).sub(new THREE.Vector3(...RAIN_POSE.at)).dot(axis)); // даль вдоль оси камеры
    const along = new THREE.Vector3(...lines.subarray(i * 6 + 3, i * 6 + 6)).sub(new THREE.Vector3(...lines.subarray(i * 6, i * 6 + 3)));
    assert.ok(Math.abs(a.distanceTo(b) / (pixel * far) - WET.rain.width_px) < 0.2, `струя ${i}: ${a.distanceTo(b) / (pixel * far)} точек`);
    assert.ok(Math.abs(b.clone().sub(a).dot(along)) < 1e-6, 'толщина — поперёк струи');
  }
});

test('сухое место: плоское пятно на верху своего габарита, тона земли, матовое, с неровным краем от имени', async () => {
  const thing = /** @type {Thing} */ (WET.objects.find((one) => one.kind === 'dry'));
  const built = await build(thing, WET_KIT);
  built.updateMatrixWorld(true);
  const drawn = new THREE.Box3().setFromObject(built, true);
  const top = thing.parts.patch[4];
  assert.ok(Math.abs(drawn.min.y - top) < 1e-6 && Math.abs(drawn.max.y - top) < 1e-6, 'пятно плоское, на верху габарита');
  const [patch] = materials(built);
  assert.equal(patch.color.getHex(), toned(Number(thing.tone)), 'тон земли под ним');
  assert.deepEqual([patch.roughness, patch.metalness], [1, 0], 'сухое — матовое');
  const corners = /** @type {[number, number][]} */ (thing.outline).length;
  assert.ok(shape(built)[0].length / 3 > corners * 4, 'край — из многих точек, а не по углам контура');
  assert.notDeepEqual(shape(await build({ ...thing, id: 'other' }, WET_KIT)), shape(built), 'другое имя — другой край');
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
  const { FLAKE, contour } = await import('../page/scenery/comic.js');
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
  const { spots } = await import('../page/scenery/comic.js');
  const look = { black: 0.1, white: 0.45, grey: 0.45 };
  const ink = new Float32Array(4);
  spots(new Float32Array([0.05, 0.2, 0.4, 0.6]), look, ink);
  assert.deepEqual([...ink], [1, 0.45, 0.45, 0].map(Math.fround));
});

test('кадр комикса: края сглажены, по туше контур — бумагой, разрешённое красное — красным, хлопок — бумага', async () => {
  const { FLAKE, KEPT, blur, makeInker } = await import('../page/scenery/comic.js');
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
  const { countdown } = await import('../page/scenery/stopwatch.js');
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

/**
 * Сколько штрихов карандаш проводит, обводя на долю k.
 * @param {number} k
 */
async function strokes(k) {
  const { pencilCircle } = await import('../page/paper.js');
  let count = 0;
  const g = new Proxy({}, { get: (_, key) => (key === 'stroke' ? () => count++ : () => {}), set: () => true });
  pencilCircle(/** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (g)), [300, 300, 120, 80], k, 211);
  return count;
}

test('обводка: на кадре события карандаш уже провёл штрих, до него — ничего, к концу события овал готов', async () => {
  const { drawn } = await import('../page/scenery/circle.js');
  for (const event of [{ start: 40, end: 64 }, { start: 0, end: 90 }]) {
    assert.equal(await strokes(drawn(event.start - 1, event)), 0, 'до слова красного нет');
    assert.ok((await strokes(drawn(event.start, event))) > 0, 'первый красный кадр — кадр события');
  }
  const event = { start: 40, end: 64 };
  assert.ok(drawn(50, event) > drawn(40, event) && drawn(50, event) < 1);
  assert.equal(drawn(63, event), 1);
  assert.equal(drawn(90, event), 1, 'и стоит до конца плана');
});

test('овал обводки: середина охвата точек, полуоси — pad половины охвата, но не меньше min_px', async () => {
  const { oval } = await import('../page/scenery/circle.js');
  assert.deepEqual(oval([[100, 200], [300, 260]], { pad: 1.25, min_px: 50 }), [200, 230, 125, 50]);
  assert.deepEqual(oval([[10, 10]], { pad: 2, min_px: 30 }), [10, 10, 30, 30], 'точку обводят видным кольцом');
  assert.throws(() => oval([], { pad: 1, min_px: 1 }), /нет точек/);
});

test('охват овала покрывает каждый штрих карандаша и не шире него больше чем на несколько точек', async () => {
  const { reach } = await import('../page/scenery/circle.js');
  const { pencilCircle } = await import('../page/paper.js');
  for (const [ring, seed] of /** @type {[[number, number, number, number], number][]} */ ([
    [[500, 900, 200, 120], 211],
    [[300, 400, 70, 70], 212],
    [[540, 1000, 400, 60], 7],
  ])) {
    let [left, top, right, bottom] = [Infinity, Infinity, -Infinity, -Infinity];
    let width = 0;
    const g = new Proxy(
      {
        set lineWidth(/** @type {number} */ w) {
          width = w;
        },
        /** @param {number} x @param {number} y */
        lineTo(x, y) {
          [left, top] = [Math.min(left, x - width / 2), Math.min(top, y - width / 2)];
          [right, bottom] = [Math.max(right, x + width / 2), Math.max(bottom, y + width / 2)];
        },
      },
      { get: (target, key) => (key in target ? Reflect.get(target, key) : () => {}), set: (target, key, v) => Reflect.set(target, key, v) },
    );
    pencilCircle(/** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (g)), ring, 1, seed);
    const box = reach(ring);
    assert.ok(box[0] <= left && box[1] <= top && box[2] >= right && box[3] >= bottom, `штрих ${[left, top, right, bottom]} за охватом ${box}`);
    const slack = 8 + 0.06 * Math.max(ring[2], ring[3]); // набухание считается от полуоси
    assert.ok(left - box[0] < slack && box[2] - right < slack && top - box[1] < slack && box[3] - bottom < slack, 'охват не намного шире штриха');
  }
});

test('обводка за кадром или в зоне Shorts — отказ со стороной; внутри безопасной части — можно', async () => {
  const { outside, safe } = await import('../page/scenery/circle.js');
  const room = safe({ top: 0.15, bottom: 0.35, left: 0.0445, right: 0.178 }, 1080, 1920);
  assert.deepEqual(room.map(Math.round), [48, 288, 888, 1248]);
  assert.equal(outside([100, 300, 800, 1200], room, 1080, 1920), null);
  assert.equal(outside([100, 300, 800, 1300], room, 1080, 1920), 'в зоне Shorts снизу');
  assert.equal(outside([20, 200, 900, 1200], room, 1080, 1920), 'в зоне Shorts слева и сверху и справа');
  assert.equal(outside([-5, 300, 800, 2000], room, 1080, 1920), 'за кадром слева и снизу');
});

test('проверка зон проходит каждый кадр: надпись или овал, ушедшие в зону на позднем кадре, — отказ с кадром и стороной', async () => {
  const { safe, stray } = await import('../page/scenery/circle.js');
  const room = safe({ top: 0.15, bottom: 0.35, left: 0.0445, right: 0.178 }, 1080, 1920);
  /** @type {(frame: number) => { what: string, box: [number, number, number, number] }[]} */
  const sinking = (frame) => [{ what: 'обводка strip: овал', box: [300, 600 + 10 * frame, 700, 900 + 10 * frame] }];
  assert.equal(stray(0, 30, sinking, room, [1080, 1920], 30), null, 'до кадра 30 овал выше нижней зоны');
  assert.equal(stray(0, 60, sinking, room, [1080, 1920], 30), 'обводка strip: овал, кадр 35 (1.17 с от начала плана): в зоне Shorts снизу');
  assert.equal(stray(36, 60, sinking, room, [1080, 1920], 30)?.startsWith('обводка strip: овал, кадр 36'), true, 'с from, а не с нуля');
});

test('закрытость цели: чужая поверхность ближе точки больше чем на допуск закрывает её, своя и дальняя — нет', async () => {
  const { hiddenShare } = await import('../page/scenery/circle.js');
  /** @type {import('../page/types.js').Eye} */
  const eye = ([x, y, z]) => [x, y, z]; // точка сцены сразу в кадре: x, y — точка, z — расстояние
  const covers = new Map([
    ['1,1', { thing: 5, far: 2 }], // чужое, ближе на 8 м — закрывает
    ['2,1', { thing: 3, far: 2 }], // своё — не закрывает
    ['3,1', { thing: 5, far: 9.98 }], // чужое, но в пределах допуска — та же поверхность
    ['4,1', { thing: 0, far: 0 }], // пусто
  ]);
  /** @type {import('../page/types.js').Whom} */
  const whom = (x, y) => covers.get(`${x},${y}`) ?? null;
  const points = /** @type {[number, number, number][]} */ ([[1, 1, 10], [2, 1, 10], [3, 1, 10], [4, 1, 10], [9, 9, 10], [4, 1, -1]]);
  assert.equal(hiddenShare(points, new Set([3]), eye, whom, 0.05), 3 / 6, 'закрыта первая, вне кадра и за камерой');
});

/**
 * Холст, который записывает, докуда дошла краска: прямоугольники, дуги, овалы и линии со штрихом.
 * @returns {{ g: CanvasRenderingContext2D, marks: { what: string, box: number[] }[] }}
 */
function recorder() {
  /** @type {{ what: string, box: number[] }[]} */
  const marks = [];
  let width = 1;
  const own = {
    set lineWidth(/** @type {number} */ w) {
      width = w;
    },
    get lineWidth() {
      return width;
    },
    /** @param {number} x @param {number} y @param {number} w @param {number} h */
    strokeRect(x, y, w, h) {
      marks.push({ what: 'rect', box: [x - width / 2, y - width / 2, x + w + width / 2, y + h + width / 2] });
    },
    /** @param {number} x @param {number} y @param {number} w @param {number} h */
    fillRect(x, y, w, h) {
      marks.push({ what: 'fill', box: [x, y, x + w, y + h] });
    },
    /** @param {number} x @param {number} y @param {number} r */
    arc(x, y, r) {
      marks.push({ what: 'arc', box: [x - r - width / 2, y - r - width / 2, x + r + width / 2, y + r + width / 2] });
    },
    /** @param {number} x @param {number} y */
    lineTo(x, y) {
      marks.push({ what: 'line', box: [x - width / 2, y - width / 2, x + width / 2, y + width / 2] });
    },
    /** @param {number} x @param {number} y @param {number} rx @param {number} ry */
    ellipse(x, y, rx, ry) {
      marks.push({ what: 'ellipse', box: [x - rx - width / 2, y - ry - width / 2, x + rx + width / 2, y + ry + width / 2] });
    },
    /** @param {string} text */
    measureText(text) {
      return { width: text.length * 20 };
    },
    createImageData(/** @type {number} */ w, /** @type {number} */ h) {
      return { data: new Uint8ClampedArray(w * h * 4) };
    },
  };
  const g = new Proxy(own, {
    get: (target, key) => (key in target ? Reflect.get(target, key) : () => {}),
    set: (target, key, value) => (key in target ? Reflect.set(target, key, value) : true),
  });
  return { g: /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (g)), marks };
}

/** @param {number[][]} boxes */
const hull = (boxes) => [0, 1, 2, 3].map((i) => (i < 2 ? Math.min : Math.max)(...boxes.map((b) => b[i])));

test('секундомер: его рамка для проверки зон охватывает весь рисунок со штрихами', async () => {
  const { drawStopwatch, stopwatchBox } = await import('../page/scenery/stopwatch.js');
  const look = { at: /** @type {[number, number]} */ ([0.72, 0.245]), radius_px: 100, ink: '#000', paper: '#fff', grey: '#888' };
  const { g, marks } = recorder();
  drawStopwatch(g, look, [1080, 1920], { left: 0.5, digit: 5 });
  const drawn = hull(marks.map((m) => m.box));
  const box = stopwatchBox(look, [1080, 1920]);
  assert.ok(box[0] <= drawn[0] && box[1] <= drawn[1] && box[2] >= drawn[2] && box[3] >= drawn[3], `${drawn} за рамкой ${box}`);
  // холст берёт толщину линии в момент дуги, а корпус обводится толще: запас рамки — до полуразницы толщин
  assert.ok(Math.max(drawn[0] - box[0], drawn[1] - box[1], box[2] - drawn[2], box[3] - drawn[3]) < 3, 'и не намного шире него');
});

test('слова комикса: проверка зон видит рамку подписи и пузырь с хвостом там же, где они нарисованы, и только звучащие', async () => {
  const { setFrame } = await import('../page/kit.js');
  setFrame(1080, 1920);
  const { g: stub } = recorder();
  /** @type {any} */ (globalThis).document = { createElement: () => ({ getContext: () => stub }) };
  const { makeComic } = await import('../page/scenery/comic.js');
  /** @type {import('../page/types.js').ComicLook} */
  const look = {
    margin_px: 34, border_px: 7, line_px: 3, crease: 45, soften_px: 3, black: 0.1, white: 0.45, grey: 0.45,
    ink: '#0a0a0a', paper: '#efe9da', text_px: 40, box: 0.66, bottom: 0.64, head: 0.92, smallest: 20,
    lines: [
      { role: 'LAZAR', text: 'Here are the footprints of the constable.', start: 0, speaker: null },
      { role: 'PELL', text: 'At two I heard glass break.', start: 5, speaker: 'pell' },
    ],
  };
  const pell = { id: 'pell', kind: 'figure', parts: {}, at: [0, 0], height: 1.7 };
  const comic = makeComic(look, [pell]);
  /** @type {(point: [number, number, number]) => [number, number]} */
  const project = () => [500, 1500];
  assert.deepEqual(comic.boxes(3, project).map((b) => b.what), ['подпись «Here are the footprints of the constable.»']);
  const { g, marks } = recorder();
  comic.words(g, 10, project);
  const [caption, balloon] = comic.boxes(10, project);
  assert.deepEqual(caption.box, marks.find((m) => m.what === 'rect')?.box);
  const drawn = marks.filter((m) => m.what === 'ellipse' || m.what === 'line');
  const [oval] = drawn.filter((m) => m.what === 'ellipse');
  const tip = Math.max(...drawn.map((m) => m.box[3]));
  assert.ok(tip > oval.box[3] + 100, 'хвост уходит к голове далеко ниже овала');
  for (const { box } of drawn) // и овал, и хвост до острия — внутри рамки, которую видит проверка зон
    assert.ok(balloon.box[0] <= box[0] && balloon.box[1] <= box[1] && balloon.box[2] >= box[2] && balloon.box[3] >= box[3]);
  assert.ok(caption.box[3] <= 0.64 * 1920 + 4 / 2, 'низ стопки подписей — на bottom');
  delete (/** @type {any} */ (globalThis).document);
});

test('пузырь фигурки, что стоит выше земли, тянется к её голове: от base, а не от тротуара', async () => {
  const { setFrame } = await import('../page/kit.js');
  setFrame(1080, 1920);
  const { g: stub } = recorder();
  /** @type {any} */ (globalThis).document = { createElement: () => ({ getContext: () => stub }) };
  const { makeComic } = await import('../page/scenery/comic.js');
  /** @type {import('../page/types.js').ComicLook} */
  const look = {
    margin_px: 34, border_px: 7, line_px: 3, crease: 45, soften_px: 3, black: 0.1, white: 0.45, grey: 0.45,
    ink: '#0a0a0a', paper: '#efe9da', text_px: 40, box: 0.66, bottom: 0.64, head: 0.92, smallest: 20,
    lines: [{ role: 'MRS HOLLIS', text: 'It was Tom!', start: 0, speaker: 'hollis' }],
  };
  const hollis = { id: 'hollis', kind: 'figure', parts: {}, at: [1, 7.8], base: 5.2, height: 1 };
  /** @type {[number, number, number][]} */
  const asked = [];
  makeComic(look, [hollis]).boxes(1, (point) => (asked.push(point), [500, 900]));
  assert.deepEqual(asked, [[1, 5.2 + 0.92, 7.8]]);
  delete (/** @type {any} */ (globalThis).document);
});

test('надпись рубрики: рамка для проверки зон — по ширине текста и кеглю, по середине кадра', async () => {
  const { setFrame } = await import('../page/kit.js');
  setFrame(1080, 1920);
  const { layoutCaption } = await import('../page/caption.js');
  const made = layoutCaption("Kira's Snapshot", 36, (text, size) => (text.length * size) / 2);
  const half = (15 * made.size) / 4;
  assert.deepEqual(made.box, [540 - half, 384 - made.size / 2, 540 + half, 384 + made.size / 2]);
});

// ------------------------------------------------------------------------------------------------------------ сводка

/** Холст, который записывает вызовы по порядку: имя и аргументы, и что ставили в свойства. */
function journal() {
  /** @type {{ call: string, args: unknown[] }[]} */
  const calls = [];
  /** @type {Record<string, unknown>} */
  const set = {};
  const g = new Proxy(set, {
    get: (target, key) =>
      typeof key === 'string' && key in target ? target[key] : (/** @type {unknown[]} */ ...args) => calls.push({ call: String(key), args }),
    set: (target, key, value) => {
      target[String(key)] = value;
      calls.push({ call: `=${String(key)}`, args: [value] });
      return true;
    },
  });
  return { g: /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (g)), calls, set };
}

test('бумага сводки: пятна бледнеют до бумаги, рёбра остаются тушью; без бумаги кадр прежний', async () => {
  const { makeInker } = await import('../page/scenery/comic.js');
  const size = 24;
  const look = { line_px: 3, crease: 45, soften_px: 2, black: 0.1, white: 0.45, grey: 0.45 };
  const inker = makeInker(look, size, size);
  /** @param {(i: number) => number} byte */
  const rgba = (byte) => Uint8ClampedArray.from({ length: size * size * 4 }, (_, i) => byte(i));
  const faces = rgba((i) => (i % 4 === 2 || i % 4 === 3 ? 255 : 128));
  const dark = rgba((i) => (i % 4 === 3 ? 255 : 10));
  const ids = new Uint32Array(size * size).fill(7);
  for (let i = 0; i < ids.length; i++) if (i % size >= 12) ids[i] = 8;
  const at = (/** @type {number} */ x, /** @type {number} */ y) => y * size + x;

  const comic = [...inker(dark, ids, faces).ink];
  assert.deepEqual([...inker(dark, ids, faces, 0).ink], comic, 'бумага 0 — комикс как был');
  const half = inker(dark, ids, faces, 0.5).ink;
  assert.ok(Math.abs(half[at(2, 5)] - 0.5) < 1e-6, 'на полпути сплошная тушь — наполовину');
  const paper = inker(dark, ids, faces, 1).ink;
  assert.equal(paper[at(2, 5)], 0, 'легла бумага — вдали от рёбер бумага');
  assert.ok(paper[at(11, 5)] > 0.5, 'ребро — тушью, а не бумагой, как было по туше');
});

test('бумага ложится плавно: до события ничего, с его конца целиком', async () => {
  const { paperShare } = await import('../page/scenery/summary.js');
  const event = /** @type {import('../page/types.js').Event} */ ({ kind: 'paper', value: true, start: 10, end: 20 });
  assert.deepEqual([0, 10, 15, 20, 40].map((frame) => paperShare(frame, event)), [0, 0, 0.5, 1, 1]);
});

/** @type {import('../page/types.js').Summary} */
const SUMMARY = {
  trails: [{ id: 'steps', text: 'Constable\n1 a.m.', path: [[0, 0, 2], [4, 0, 2]], at: [1, 0, 2], label: [1, 0, 4], tone: 0.2 }],
  claim: { text: 'Pell: a man climbed out', path: [[2, 2, 0], [2, 0, 3]], label: [2, 0, 4] },
  notes: [{ text: 'No awning', at: [3, 3, 0], label: [3, 5, 0] }],
  circles: [],
  text_px: 40,
  label_px: 300,
  trail_px: 12,
  line_px: 3,
  dash_px: [20, 13],
  ink: '#0a0a0a',
  paper: '#efe9da',
};
const MEASURE = (/** @type {string} */ text, /** @type {number} */ size) => (text.length * size) / 2;

test('подписи сводки: строки по переводу строки и по ширине label_px, рамка — серединой в точке подписи', async () => {
  const { labelBox, labelBoxes, layoutLabels, overlap } = await import('../page/scenery/summary.js');
  const labels = layoutLabels(SUMMARY, MEASURE);
  assert.deepEqual(labels.map((l) => l.rows), [['Constable', '1 a.m.'], ['Pell: a man', 'climbed out'], ['No awning']]);
  assert.deepEqual(labels.map((l) => l.target), [[1, 0, 2], null, [3, 3, 0]], 'у версии выноски нет: её стрелка — к подписи');
  const pad = 40 * 0.4;
  assert.equal(labels[0].width, MEASURE('Constable', 40) + 2 * pad);
  assert.ok(labels.every((l) => l.width <= SUMMARY.label_px), 'не шире label_px');
  const box = labelBox(labels[2], [500, 600]);
  assert.deepEqual([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], [500, 600]);
  assert.equal(box[2] - box[0], labels[2].width + 4, 'со штрихом рамки');
  /** @type {import('../page/types.js').Eye} */
  const eye = (point) => [point[0] * 100, point[1] * 100, point[2] === 4 ? -1 : 5];
  assert.throws(() => labelBoxes(labels, eye, (p) => p), /подпись цепочки steps: её точка за камерой/);
  assert.ok(overlap([0, 0, 10, 10], [5, 5, 20, 20]) && !overlap([0, 0, 10, 10], [10, 0, 20, 10]));
});

test('подписи сводки рисуются там, где их рамку видит проверка зон', async () => {
  const { drawLabels, labelBoxes, layoutLabels } = await import('../page/scenery/summary.js');
  const labels = layoutLabels(SUMMARY, MEASURE);
  /** @type {import('../page/types.js').Eye} */
  const eye = (point) => [100 + point[0] * 100, 300 + point[2] * 100 - point[1] * 50, 5];
  const { g, marks } = recorder();
  drawLabels(g, SUMMARY, labels, eye, (p) => p, 1);
  const rects = marks.filter((m) => m.what === 'rect').map((m) => m.box);
  assert.deepEqual(rects, labelBoxes(labels, eye, (p) => p).map((b) => b.box));
  const { g: none, marks: nothing } = recorder();
  drawLabels(none, SUMMARY, labels, eye, (p) => p, 0);
  assert.equal(nothing.length, 0, 'до бумаги подписей нет');
});

test('схема сводки — внутри панели: рисунок обрезан её рамкой, до бумаги не рисуется', async () => {
  const { drawSchema, layoutLabels } = await import('../page/scenery/summary.js');
  const labels = layoutLabels(SUMMARY, MEASURE);
  /** @type {import('../page/types.js').Eye} */
  const eye = (point) => [point[0] * 100, point[2] * 100, 5];
  const area = /** @type {[number, number, number, number]} */ ([41, 41, 1039, 1879]);
  const { g, calls } = journal();
  drawSchema(g, SUMMARY, labels, eye, (p) => p, 0.5, area);
  const names = calls.map((c) => c.call);
  assert.deepEqual(calls.find((c) => c.call === 'rect')?.args, [41, 41, 998, 1838]);
  assert.ok(names.indexOf('clip') < names.indexOf('stroke'), 'сначала рамка панели, потом линии');
  assert.ok(calls.some((c) => c.call === 'setLineDash' && JSON.stringify(c.args[0]) === '[20,13]'), 'версия — пунктиром');
  const { g: none, calls: nothing } = journal();
  drawSchema(none, SUMMARY, labels, eye, (p) => p, 0, area);
  assert.equal(nothing.length, 0);
});

test('рубрика на бумаге сводки темнеет до туши и теряет тень; без бумаги — кремовая с тенью', async () => {
  const { setFrame } = await import('../page/kit.js');
  setFrame(1080, 1920);
  const { layoutCaption, writeCaption } = await import('../page/caption.js');
  const made = layoutCaption("Kira's Snapshot", 36, MEASURE);
  const plain = journal();
  writeCaption(plain.g, made);
  assert.deepEqual([plain.set.fillStyle, plain.set.shadowColor], ['#efe9da', 'rgba(0,0,0,0.85)']);
  const paper = journal();
  writeCaption(paper.g, made, { ink: '#0a0a0a', k: 1 });
  assert.deepEqual([paper.set.fillStyle, paper.set.shadowColor], ['rgb(10, 10, 10)', 'rgba(0,0,0,0)']);
});

test('путь схемы, уходящий за камеру, обрезается там, где уходит, а не соединяется хордой', async () => {
  const { frontRuns } = await import('../page/scenery/summary.js');
  /** @type {import('../page/types.js').Eye} */
  const eye = (point) => [point[0] * 100, point[1] * 100, point[2]]; // глубина — z точки
  const runs = frontRuns([[0, 0, 2], [1, 0, -2], [2, 0, 2]], eye, (p) => p);
  assert.equal(runs.length, 2, 'две части: до камеры и после');
  assert.ok(runs[0][1][0] < 50 && runs[0][1][0] > 49, 'первая кончается у камеры, на середине отрезка');
  assert.ok(runs[1][0][0] > 150 && runs[1][0][0] < 151, 'вторая начинается у камеры');
  assert.deepEqual(frontRuns([[0, 0, -1], [1, 0, -1]], eye, (p) => p), [], 'весь путь за камерой — ничего');
  assert.deepEqual(frontRuns([[0, 0, 2], [1, 0, 2]], eye, (p) => p), [[[0, 0], [100, 0]]]);
});

test('знаки схемы для проверки подписей: острие стрелки у конца версии и точки выносок на уликах', async () => {
  const { arrowHead, labelBoxes, layoutLabels, overlap, schemaMarks } = await import('../page/scenery/summary.js');
  const labels = layoutLabels(SUMMARY, MEASURE);
  /** @type {import('../page/types.js').Eye} */
  const eye = (point) => [100 + point[0] * 100, 300 + point[2] * 100 - point[1] * 50, 5];
  const marks = schemaMarks(SUMMARY, labels, eye, (p) => p);
  const head = arrowHead(SUMMARY, eye, (p) => p);
  assert.ok(head);
  assert.deepEqual(marks.map((m) => m.what), [
    'стрелку версии «Pell: a man climbed out»',
    'точку выноски: подпись цепочки steps',
    'точку выноски: подпись «No awning»',
  ]);
  const end = eye([2, 0, 3]);
  const arrow = marks[0].box;
  assert.ok(arrow[0] <= end[0] && end[0] <= arrow[2] && arrow[1] <= end[1] && end[1] <= arrow[3], 'острие — у конца пути');
  assert.ok(!overlap(labelBoxes(labels, eye, (p) => p)[1].box, arrow), 'подпись версии в метре от конца — мимо стрелки');
  /** @type {import('../page/types.js').Summary} */
  const close = { ...SUMMARY, claim: { text: 'Pell: a man climbed out', path: [[2, 2, 0], [2, 0, 3]], label: [2, 0, 3.5] } };
  const near = labelBoxes(layoutLabels(close, MEASURE), eye, (p) => p);
  assert.ok(overlap(near[1].box, arrow), 'подпись в полуметре закрывает стрелку — это видно проверке');
  /** @type {import('../page/types.js').Eye} */
  const away = (point) => [point[0], point[1], point[2] === 3 ? -1 : 5];
  assert.equal(arrowHead(SUMMARY, away, (p) => p), null, 'конец версии за камерой — стрелки нет');
});

test('подпись на обводке: по эллипсу со штрихом, а не по описанному прямоугольнику', async () => {
  const { onOval, reach } = await import('../page/scenery/circle.js');
  /** @type {[number, number, number, number]} */
  const ring = [500, 500, 100, 60];
  const outer = reach(ring);
  assert.ok(onOval([480, 480, 520, 520], ring), 'внутри овала — на улике');
  assert.ok(onOval([590, 490, 700, 510], ring), 'на штрихе справа');
  assert.ok(!onOval([outer[2] - 10, outer[3] - 10, outer[2] + 50, outer[3] + 50], ring), 'в углу охвата, мимо овала');
  assert.ok(!onOval([700, 700, 800, 800], ring));
});

/** @type {import('../page/types.js').PinsLook} */
const PINS = { text_px: 36, label_px: 320, line_px: 3.5, ink: '#0a0a0a', paper: '#efe9da' };

test('метки мест из собранной сцены — подписи с выноской к месту, тем же видом, что подписи сводки', async () => {
  const { layoutPins } = await import('../page/scenery/summary.js');
  /** @type {{ pins: import('../page/types.js').Pin[] }} */
  const { pins } = read('./stage.json');
  assert.deepEqual(pins, [{ text: 'The lamp', at: [2, 3, 2], label: [2, 3.6, 3] }], 'договор с Python: метки — в сцене');
  const [label] = layoutPins(pins, PINS, MEASURE);
  assert.deepEqual([label.what, label.rows, label.size, label.target], ['метка «The lamp»', ['The lamp'], 36, [2, 3, 2]]);
  const long = layoutPins([{ text: "Mrs Hollis's window", at: [0, 0, 1], label: [0, 0, 2] }], PINS, MEASURE)[0];
  assert.deepEqual(long.rows, ["Mrs Hollis's", 'window'], 'шире label_px — на строки');
});

test('метка рисуется там, где её рамку видит проверка, и идёт за точкой сцены вместе с выноской', async () => {
  const { drawLabels, drawLeaders, labelBoxes, layoutPins } = await import('../page/scenery/summary.js');
  const pins = layoutPins([{ text: 'The door', at: [1, 0, 0], label: [1, 2, 0] }], PINS, MEASURE);
  const area = /** @type {[number, number, number, number]} */ ([0, 0, 1080, 1920]);
  for (const shift of [0, 250]) {
    /** @type {import('../page/types.js').Eye} */
    const eye = (point) => [300 + shift + point[0] * 100, 900 - point[1] * 100, 5];
    const { g, marks } = recorder();
    drawLeaders(g, PINS, pins, eye, (p) => p, 1, area);
    drawLabels(g, PINS, pins, eye, (p) => p, 1);
    const box = labelBoxes(pins, eye, (p) => p)[0].box;
    const rects = marks.filter((m) => m.what === 'rect');
    assert.equal(rects.length, 1);
    rects[0].box.forEach((v, i) => assert.ok(Math.abs(v - box[i]) < 1e-9, `рамка ${rects[0].box} ≠ ${box}`));
    assert.deepEqual([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], [400 + shift, 700], 'серединой в точке подписи');
    const dot = marks.find((m) => m.what === 'arc')?.box ?? [];
    assert.deepEqual([(dot[0] + dot[2]) / 2, (dot[1] + dot[3]) / 2], [400 + shift, 900], 'точка выноски — на месте');
  }
});

test('метка в зоне Shorts, за панелью, на другой метке, на словах, на секундомере или обводке — отказ с кадром', async () => {
  const { misplaced } = await import('../page/scenery/summary.js');
  /** @type {[number, number, number, number]} */
  const room = [48, 288, 887, 1248];
  /** @type {[number, number, number, number]} */
  const area = [41, 41, 1039, 1879];
  const when = ', кадр 7 (0.29 с от начала плана)';
  /** @param {[number, number, number, number]} box */
  const pin = (box, what = 'метка «The door»') => ({ what, box });
  const good = pin([300, 600, 500, 650]);
  /** @type {[number, number, number, number]} */
  const stopwatch = [600, 370, 800, 570];
  /** @type {{ what: string, box: [number, number, number, number] }[]} */
  const near = [{ what: 'секундомер', box: stopwatch }, { what: 'подпись LAZAR', box: [100, 1100, 800, 1200] }];
  const fine = misplaced([good, pin([300, 700, 500, 750], 'метка «Alfie’s corner»')], near, [], room, area, [1080, 1920], when);
  assert.equal(fine, null);
  const cases = [
    [[pin([300, 200, 500, 250])], [], 'метка «The door», кадр 7 (0.29 с от начала плана): в зоне Shorts сверху'],
    [[pin([300, 1880, 500, 1900])], [], 'в зоне Shorts снизу'],
    [[pin([-10, 600, 100, 650])], [], 'за кадром слева'],
    [[good, pin([450, 620, 600, 680], 'метка «Alfie’s corner»')], [], 'наезжает на метка «Alfie’s corner»'],
    [[pin([500, 1150, 700, 1190])], [], 'наезжает на подпись LAZAR'],
    [[pin([700, 500, 850, 560])], [], 'наезжает на секундомер'],
    [[good], [{ what: 'обводку canopy', ring: /** @type {[number, number, number, number]} */ ([400, 625, 40, 20]) }], 'наезжает на обводку canopy'],
  ];
  for (const [placed, rings, expected] of cases) {
    const wrong = misplaced(/** @type {any} */ (placed), near, /** @type {any} */ (rings), room, area, [1080, 1920], when);
    assert.ok(wrong?.includes(String(expected)) && wrong.includes('кадр 7'), `${wrong} ≠ ${expected}`);
  }
  const inner = /** @type {[number, number, number, number]} */ ([350, 41, 1039, 1879]);
  assert.match(String(misplaced([good], [], [], room, inner, [1080, 1920], when)), /выходит за панель/);
});

test('метка, чья точка за камерой, — отказ с кадром', async () => {
  const { labelBoxes, layoutPins } = await import('../page/scenery/summary.js');
  const pins = layoutPins([{ text: 'The door', at: [1, 0, 0], label: [1, 2, -3] }], PINS, MEASURE);
  /** @type {import('../page/types.js').Eye} */
  const eye = (point) => [point[0], point[1], point[2]];
  assert.throws(() => labelBoxes(pins, eye, (p) => p, ', кадр 3'), /метка «The door», кадр 3: её точка за камерой/);
});

// ------------------------------------------------------------------------- сводка-разрез (docs/ARCHIVE/TZ-sightlines.md)

/** @type {import('../page/types.js').Section} */
const SECTION = {
  frame: { z: [-1, 7], y: [-0.5, 7.5] },
  facing: 1,
  cuts: [[0, 2.5, 1.5, 2.6], [-4, 0, -0.2, 5]],
  beyond: [[1.8, 1.8, 2, 2.2]],
  figures: [],
  sights: [
    { who: 'high', eye: [1.5, 6.8, 6], to: [1.5, 2.6, 1.17], stop: 'canopy', start: 10, end: 20 },
    { who: 'low', eye: [1.5, 1.4, 5], to: [1.5, 1.5, -0.1], stop: null, start: 20, end: 30 },
  ],
};
/** @type {import('../page/types.js').Summary} */
const SECTIONED = {
  trails: [], claim: null, notes: [], circles: [], text_px: 36, label_px: 300, trail_px: 12, line_px: 3.5, dash_px: [20, 13],
  ink: '#0a0a0a', paper: '#efe9da', section: SECTION, sight_px: 5, stop_px: 30, grey: 0.45,
};

test('разрез вписан в своё место одним масштабом, посередине; без перспективы и с той стороны, куда смотрит камера', async () => {
  const { fitSection } = await import('../page/scenery/section.js');
  /** @type {[number, number, number, number]} */
  const room = [100, 400, 900, 1000];
  const { eye, box, scale } = fitSection(SECTION, room);
  assert.equal(scale, 600 / 8, 'по высоте: окно 8 × 8 м, места 800 × 600');
  assert.deepEqual(box, [200, 400, 800, 1000], 'посередине места по ширине');
  assert.deepEqual(eye([0, -0.5, -1]), [200, 1000, 1], 'левый нижний угол окна');
  assert.deepEqual(eye([9, 7.5, 7]), [800, 400, 1], 'x сцены не важен, всё перед камерой');
  const back = fitSection({ ...SECTION, facing: -1 }, room).eye;
  assert.deepEqual(back([0, -0.5, -1]), [800, 1000, 1], 'камера к −x: z идёт влево');
});

test('место разреза — ниже рубрики и выше слов с полем, в безопасной части панели; места нет — отказ', async () => {
  const { sectionRoom } = await import('../page/scenery/section.js');
  /** @type {[number, number, number, number]} */
  const room = [48, 288, 887, 1248];
  /** @type {[number, number, number, number]} */
  const area = [41, 41, 1039, 1879];
  /** @type {[number, number, number, number][]} */
  const words = [[60, 1045, 730, 1230]];
  assert.deepEqual(sectionRoom(room, area, [200, 340, 880, 420], words, 34), [48, 454, 887, 1011]);
  assert.deepEqual(sectionRoom(room, area, null, [], 34), room, 'без рубрики и слов — вся безопасная часть');
  assert.throws(() => sectionRoom(room, area, [200, 340, 880, 1000], words, 34), /разрезу сводки нет места/);
});

test('линии взгляда растут по очереди от глаз и кончаются штрихом на преграде или точкой на цели', async () => {
  const { drawSection, fitSection, sightAt } = await import('../page/scenery/section.js');
  const fit = fitSection(SECTION, [0, 0, 800, 800]);
  const [high, low] = SECTION.sights;
  assert.deepEqual([sightAt(high, fit.eye, 9).k, sightAt(high, fit.eye, 15).k, sightAt(high, fit.eye, 20).k], [0, 0.5, 1]);
  assert.equal(sightAt(low, fit.eye, 20).k, 0, 'вторая начинается, когда кончилась первая');
  const ends = (/** @type {number} */ frame) => {
    const { g, marks } = recorder();
    drawSection(g, SECTIONED, fit, new Map(), 1, frame);
    return marks.filter((m) => m.what === 'line' && m.box[2] - m.box[0] === SECTIONED.sight_px).map((m) => m.box);
  };
  const [half] = ends(15);
  const [ex, ey] = sightAt(high, fit.eye, 15).from.map((v, i) => v + (sightAt(high, fit.eye, 15).to[i] - v) / 2);
  assert.deepEqual([(half[0] + half[2]) / 2, (half[1] + half[3]) / 2], [ex, ey], 'на полпути — середина линии');
  assert.equal(ends(20).length, 2, 'готовая линия с преградой — сама линия и штрих обрыва');
  assert.equal(ends(30).length, 3, 'дошедшая до цели — без штриха');
});

test('штрих обрыва — поперёк линии, серединой в её конце, длиной stop_px', async () => {
  const { stopTick } = await import('../page/scenery/section.js');
  const [a, b] = stopTick([0, 0], [100, 0], 30);
  assert.deepEqual([a, b], [[100, 15], [100, -15]]);
  const [c, d] = stopTick([0, 0], [30, 40], 10);
  assert.ok(Math.abs(Math.hypot(c[0] - d[0], c[1] - d[1]) - 10) < 1e-9 && Math.abs((c[0] - d[0]) * 30 + (c[1] - d[1]) * 40) < 1e-9);
});

test('подпись на линии взгляда, на её начале или на штрихе обрыва — отказ; рядом с линией — можно', async () => {
  const { crosses, misplaced } = await import('../page/scenery/summary.js');
  const { fitSection, sightMarks } = await import('../page/scenery/section.js');
  assert.ok(crosses([40, -5, 60, 5], [0, 0], [100, 0], 1), 'поперёк');
  assert.ok(!crosses([40, 10, 60, 20], [0, 0], [100, 0], 1), 'над линией');
  assert.ok(crosses([40, 3, 60, 20], [0, 0], [100, 0], 4), 'толщина линии задевает');
  assert.ok(!crosses([110, -5, 120, 5], [0, 0], [100, 0], 1), 'за концом отрезка');
  const fit = fitSection(SECTION, [48, 288, 887, 1248]);
  const strokes = sightMarks(SECTIONED, fit.eye);
  assert.deepEqual(strokes.map((s) => s.what), [
    'линию взгляда high', 'начало линии взгляда high', 'обрыв линии взгляда high',
    'линию взгляда low', 'начало линии взгляда low', 'конец линии взгляда low',
  ]);
  const { from, to } = strokes[0];
  const mid = [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2];
  /** @param {[number, number, number, number]} box */
  const label = (box) => [{ what: 'подпись «Mrs Hollis»', box }];
  const room = /** @type {[number, number, number, number]} */ ([48, 288, 887, 1248]);
  const area = /** @type {[number, number, number, number]} */ ([41, 41, 1039, 1879]);
  const on = misplaced(label([mid[0] - 40, mid[1] - 10, mid[0] + 40, mid[1] + 10]), [], [], room, area, [1080, 1920], ', кадр 9', strokes);
  assert.equal(on, 'подпись «Mrs Hollis», кадр 9: наезжает на линию взгляда high');
  const off = misplaced(label([60, 300, 120, 330]), [], [], room, area, [1080, 1920], ', кадр 9', strokes);
  assert.equal(off, null);
  const [tick] = [strokes[2]];
  const end = misplaced(label([tick.to[0] - 2, tick.to[1] - 2, tick.to[0] + 2, tick.to[1] + 2]), [], [], room, area, [1080, 1920], '', strokes.slice(2, 3));
  assert.match(String(end), /наезжает на обрыв линии взгляда high/);
});

test('сечения — заливкой без швов между частями, предметы за разрезом — контуром, всё в окне чертежа', async () => {
  const { drawSection, fitSection } = await import('../page/scenery/section.js');
  const fit = fitSection(SECTION, [0, 0, 800, 800]);
  const { g, marks } = recorder();
  drawSection(g, SECTIONED, fit, new Map(), 1, 0);
  const rects = marks.filter((m) => m.what === 'rect');
  const fills = marks.filter((m) => m.what === 'fill');
  assert.equal(fills.length, SECTION.cuts.length);
  assert.equal(rects.length, SECTION.cuts.length + SECTION.beyond.length);
  const [first] = rects;
  const [fill] = fills;
  assert.ok(first.box[0] < fill.box[0] && first.box[2] > fill.box[2], 'контур сечения шире заливки: снаружи остаётся его половина');
  const before = recorder();
  drawSection(before.g, SECTIONED, fit, new Map(), 0, 50);
  assert.equal(before.marks.length, 0, 'до бумаги разреза нет');
});

test('комната: стены изнутри своего тона, снаружи — фасада; штора — полотно в проёме лицом в комнату (ФТ-1, ФТ-2)', async () => {
  const thing = /** @type {Thing} */ (STAGE.objects.find((one) => one.kind === 'room'));
  const built = await build(thing);
  for (const name of ['front-left', 'front-below', 'back', 'upper']) assert.ok(fills(drawnPart(built, name), thing.parts[name]), name);
  const tones = (/** @type {string} */ name) => {
    const mesh = /** @type {THREE.Mesh} */ (built.getObjectByName(name));
    return /** @type {THREE.MeshStandardMaterial[]} */ (mesh.material).map((material) => material.color.getHex());
  };
  const [outside, inside] = [toned(Number(thing.tone)), toned(Number(thing.inside))];
  assert.deepEqual(tones('front-left').slice(4), [outside, inside], 'стена на улицу: +z — фасад, −z — комната');
  assert.equal(tones('upper')[3], inside, 'потолок — изнутри');
  assert.equal(tones('back')[5], outside, 'задняя стена снаружи — фасад');
  const blind = /** @type {THREE.Mesh} */ (built.getObjectByName('blind'));
  const box = drawnPart(built, 'blind');
  const [x0, y0, z0, x1, y1, z1] = thing.parts.blind;
  assert.ok(Math.abs(box.min.x - x0) < 1e-6 && Math.abs(box.max.y - y1) < 1e-6 && Math.abs(box.min.y - y0) < 1e-6 && Math.abs(box.max.x - x1) < 1e-6);
  assert.ok(Math.abs(box.min.z - (z0 + z1) / 2) < 1e-6, 'полотно — посередине своего габарита');
  const normal = new THREE.Vector3().fromBufferAttribute(/** @type {THREE.BufferAttribute} */ (blind.geometry.getAttribute('normal')), 0);
  assert.deepEqual(normal.toArray().map((v) => Math.round(v)), [0, 0, -1], 'лицом в комнату');
  const material = /** @type {THREE.MeshStandardMaterial} */ (blind.material);
  assert.equal(material.side, THREE.DoubleSide);
  assert.equal(material.color.getHex(), toned(Number(thing.cloth)));
  assert.ok(blind.castShadow && blind.receiveShadow, 'свет на улицу — только сквозь штору; тени ложатся на неё');
});

test('штора считает свет одинаково с обеих сторон: нормаль к камере не разворачивается', async () => {
  const { THROUGH, curtain } = await import('../page/scenery/kinds/room.js');
  assert.ok(THREE.ShaderChunk.normal_fragment_begin.includes('normal *= faceDirection;'), 'three.js разворачивает нормаль');
  assert.ok(!THROUGH.includes('normal *= faceDirection;'));
  const material = /** @type {THREE.MeshStandardMaterial} */ (curtain([0, 0, 0, 1, 1, 0.01], 0.9).material);
  const shader = { fragmentShader: 'a\n#include <normal_fragment_begin>\nb' };
  material.onBeforeCompile(/** @type {any} */ (shader), /** @type {any} */ (null));
  assert.equal(shader.fragmentShader, `a\n${THROUGH}\nb`);
});

test('настольная лампа: горящая светит из лампочки с чёткими тенями по настройкам; лампочка тени не бросает', async () => {
  const thing = /** @type {Thing} */ (STAGE.objects.find((one) => one.kind === 'table-lamp'));
  const light = /** @type {{ power: number, reach: number, map: number, bias: number, near: number }} */ (thing.light);
  const built = await build(thing);
  /** @type {THREE.PointLight[]} */
  const lights = [];
  built.traverse((object) => object instanceof THREE.PointLight && lights.push(object));
  assert.equal(lights.length, 1);
  const [point] = lights;
  const [x0, y0, z0, x1, y1, z1] = thing.parts.bulb;
  assert.deepEqual(point.position.toArray(), [(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2], 'свет — из лампочки');
  assert.ok(point.castShadow);
  assert.deepEqual([point.intensity, point.distance, point.shadow.mapSize.x, point.shadow.bias, point.shadow.camera.near], [light.power, light.reach, light.map, light.bias, light.near]);
  assert.equal(/** @type {THREE.Mesh} */ (built.getObjectByName('bulb')).castShadow, false);
  const dark = await build({ ...thing, lit: false });
  let shining = 0;
  dark.traverse((object) => { if (object instanceof THREE.Light) shining += 1; });
  assert.equal(shining, 0, 'не горит — не светит');
});

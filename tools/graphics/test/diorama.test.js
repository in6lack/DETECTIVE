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
  const { drawn } = await import('../page/diorama/circle.js');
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
  const { oval } = await import('../page/diorama/circle.js');
  assert.deepEqual(oval([[100, 200], [300, 260]], { pad: 1.25, min_px: 50 }), [200, 230, 125, 50]);
  assert.deepEqual(oval([[10, 10]], { pad: 2, min_px: 30 }), [10, 10, 30, 30], 'точку обводят видным кольцом');
  assert.throws(() => oval([], { pad: 1, min_px: 1 }), /нет точек/);
});

test('охват овала покрывает каждый штрих карандаша и не шире него больше чем на несколько точек', async () => {
  const { reach } = await import('../page/diorama/circle.js');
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
  const { outside, safe } = await import('../page/diorama/circle.js');
  const room = safe({ top: 0.15, bottom: 0.35, left: 0.0445, right: 0.178 }, 1080, 1920);
  assert.deepEqual(room.map(Math.round), [48, 288, 888, 1248]);
  assert.equal(outside([100, 300, 800, 1200], room, 1080, 1920), null);
  assert.equal(outside([100, 300, 800, 1300], room, 1080, 1920), 'в зоне Shorts снизу');
  assert.equal(outside([20, 200, 900, 1200], room, 1080, 1920), 'в зоне Shorts слева и сверху и справа');
  assert.equal(outside([-5, 300, 800, 2000], room, 1080, 1920), 'за кадром слева и снизу');
});

test('проверка зон проходит каждый кадр: надпись или овал, ушедшие в зону на позднем кадре, — отказ с кадром и стороной', async () => {
  const { safe, stray } = await import('../page/diorama/circle.js');
  const room = safe({ top: 0.15, bottom: 0.35, left: 0.0445, right: 0.178 }, 1080, 1920);
  /** @type {(frame: number) => { what: string, box: [number, number, number, number] }[]} */
  const sinking = (frame) => [{ what: 'обводка strip: овал', box: [300, 600 + 10 * frame, 700, 900 + 10 * frame] }];
  assert.equal(stray(0, 30, sinking, room, [1080, 1920], 30), null, 'до кадра 30 овал выше нижней зоны');
  assert.equal(stray(0, 60, sinking, room, [1080, 1920], 30), 'обводка strip: овал, кадр 35 (1.17 с от начала плана): в зоне Shorts снизу');
  assert.equal(stray(36, 60, sinking, room, [1080, 1920], 30)?.startsWith('обводка strip: овал, кадр 36'), true, 'с from, а не с нуля');
});

test('закрытость цели: чужая поверхность ближе точки больше чем на допуск закрывает её, своя и дальняя — нет', async () => {
  const { hiddenShare } = await import('../page/diorama/circle.js');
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
  const { drawStopwatch, stopwatchBox } = await import('../page/diorama/stopwatch.js');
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
  const { makeComic } = await import('../page/diorama/comic.js');
  /** @type {import('../page/types.js').ComicLook} */
  const look = {
    kind: 'comic', margin_px: 34, border_px: 7, line_px: 3, crease: 45, soften_px: 3, black: 0.1, white: 0.45, grey: 0.45,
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
  const { makeInker } = await import('../page/diorama/comic.js');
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
  const { paperShare } = await import('../page/diorama/summary.js');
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
  inker: { line_px: 3, crease: 45, soften_px: 2, black: 0.1, white: 0.45, grey: 0.45 },
};
const MEASURE = (/** @type {string} */ text, /** @type {number} */ size) => (text.length * size) / 2;

test('подписи сводки: строки по переводу строки и по ширине label_px, рамка — серединой в точке подписи', async () => {
  const { labelBox, labelBoxes, layoutLabels, overlap } = await import('../page/diorama/summary.js');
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
  const { drawLabels, labelBoxes, layoutLabels } = await import('../page/diorama/summary.js');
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
  const { drawSchema, layoutLabels } = await import('../page/diorama/summary.js');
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
  const { frontRuns } = await import('../page/diorama/summary.js');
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
  const { arrowHead, labelBoxes, layoutLabels, overlap, schemaMarks } = await import('../page/diorama/summary.js');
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
  const { onOval, reach } = await import('../page/diorama/circle.js');
  /** @type {[number, number, number, number]} */
  const ring = [500, 500, 100, 60];
  const outer = reach(ring);
  assert.ok(onOval([480, 480, 520, 520], ring), 'внутри овала — на улике');
  assert.ok(onOval([590, 490, 700, 510], ring), 'на штрихе справа');
  assert.ok(!onOval([outer[2] - 10, outer[3] - 10, outer[2] + 50, outer[3] + 50], ring), 'в углу охвата, мимо овала');
  assert.ok(!onOval([700, 700, 800, 800], ring));
});

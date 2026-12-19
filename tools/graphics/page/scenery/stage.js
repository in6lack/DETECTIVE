// Сцена загадки на видеокарте: свой canvas WebGL, один на страницу. Строит собранную сцену из библиотеки предметов,
// ставит свет суток и рисует проходы кадра для комикса камерой плана. Между планами сцена освобождается: геометрии,
// материалы, текстуры, свет с картами теней.
import * as THREE from 'three';
import { H, W, makeCanvas } from '../kit.js';
import { KEPT, FLAKE } from './comic.js';
import { chance } from './common.js';
import { rainfall } from './rain.js';

/** @import { Passes, Pose, SceneView, Stage, Thing, Eye, Whom } from '../types.js' */
/** @import { Kit } from './common.js' */

// Свет суток: небо и туман, рассеянный свет, луна или солнце, выдержка. Числа — по пробе var/shorts-look.
const TIMES = {
  night: {
    sky: 0x06070a,
    fog: [9, 34],
    ambient: [0x8a96aa, 0x1a1a1a, 0.12],
    source: { color: 0x9fb0c8, power: 0.25, from: [-8, 14, 10], shadow: false },
    exposure: 1.15,
  },
  dawn: {
    sky: 0xc4c6c8,
    fog: [12, 70],
    ambient: [0xe8ecf0, 0x8a8a88, 1.5],
    source: { color: 0xfff4e6, power: 1.1, from: [-10, 9, 12], shadow: true },
    exposure: 0.95,
  },
};
const SUN_SHADOW = { map: 4096, radius: 6, bias: -0.0005, far: 80 };
const FAR = 200; // дальняя плоскость камеры, м
const FLAT = [32, 223]; // плоские цвета проходов комикса — каналы в этих пределах, sRGB
const SNOWFALL = { flakes: 4000, size: 0.045, fall: 0.9, height: 12, tone: 0xf2f2ee }; // fall — м/с

/** @type {THREE.WebGLRenderer | undefined} */
let renderer;
/** @type {THREE.Scene | undefined} */
let world;
/** @type {((seconds: number, pose: Pose) => void) | undefined} */
let weather; // снегопад или дождь: ставит хлопья и струи на секунду и камеру кадра
/** @type {THREE.Object3D | undefined} */
let unlit; // что прячется в проходе света: струи дождя
/** @type {ReturnType<typeof flatten> | undefined} */
let flat; // наряды комикса: заводятся с первым его кадром
/** @type {ReturnType<typeof tagged> | undefined} */
let whose; // наряд прохода «кто где»: заводится с первой проверкой обводки
/** @type {THREE.WebGLRenderTarget | undefined} */
let plain; // цель прохода «кто где»: без сглаживания, иначе номера предметов на краях смешались бы

// Проход «кто где»: в каждой точке — номер предмета (R, G) и расстояние от камеры вдоль её оси (B, A), по 16 бит.
const WHOSE_VERTEX = `
#include <common>
varying float far;
void main() {
  #include <begin_vertex>
  #include <project_vertex>
  far = -mvPosition.z;
}`;
const WHOSE_FRAGMENT = `
uniform float who;
uniform float reach;
varying float far;
void main() {
  float d = floor(clamp(far / reach, 0.0, 1.0) * 65535.0 + 0.5);
  float high = floor(d / 256.0);
  gl_FragColor = vec4(floor(who / 256.0), mod(who, 256.0), high, d - high * 256.0) / 255.0;
}`;
const WHOSE_MAX = 65535; // предметов в сцене не больше: номер — 16 бит

/**
 * Построить сцену плана; прежняя освобождается.
 * @param {Stage} stage
 * @param {SceneView} view
 */
export async function show(stage, view) {
  release();
  renderer ??= makeRenderer();
  const time = TIMES[stage.time];
  const kit = {
    warm: new THREE.Color(stage.warm),
    lying: stage.snow.lying,
    wet: stage.wet ?? null,
    night: stage.time === 'night',
    canvas: (/** @type {number} */ w, /** @type {number} */ h) => makeCanvas(w, h),
  };
  world = new THREE.Scene();
  world.background = new THREE.Color(time.sky);
  world.fog = new THREE.Fog(time.sky, time.fog[0], time.fog[1]);
  const [up, down, power] = time.ambient;
  world.add(new THREE.HemisphereLight(up, down, power));
  for (const [i, thing] of stage.objects.entries()) {
    const built = place(await build(thing, kit), thing);
    built.traverse((object) => (object.userData.thing = i + 1)); // номер предмета для прохода «кто где»; 0 — пусто
    world.add(built);
  }
  if (stage.objects.length > WHOSE_MAX) throw new Error(`предметов в сцене ${stage.objects.length} — больше ${WHOSE_MAX}`);
  world.add(source(time.source, bounds(stage.objects)));
  const box = bounds(stage.objects);
  const rain = stage.rain ? rainfall(world, stage.rain, box) : undefined;
  weather = stage.snow.falling ? snowfall(world, box) : rain?.update;
  unlit = rain?.mesh;
  renderer.toneMappingExposure = time.exposure;
  return {
    /**
     * Проходы кадра для комикса — свет, предметы плоскими цветами, нормали — в буферы passes, строками снизу вверх,
     * как их отдаёт видеокарта.
     * @param {Pose} pose
     * @param {number} seconds
     * @param {Passes} passes
     */
    passes(pose, seconds, passes) {
      if (!renderer || !world) throw new Error('сцена уже освобождена');
      weather?.(seconds, pose);
      const camera = lens(pose, view.near);
      if (unlit) unlit.visible = false;
      renderer.render(world, camera);
      if (unlit) unlit.visible = true;
      read(passes.lit);
      const [background, fog] = [world.background, world.fog];
      world.background = new THREE.Color(0);
      world.fog = null;
      flat ??= flatten(world);
      flat.wear('ids');
      renderer.render(world, camera);
      read(new Uint8Array(passes.ids.buffer));
      flat.wear('normals');
      renderer.render(world, camera);
      read(passes.normals);
      flat.wear('own');
      world.background = background;
      world.fog = fog;
    },
    /**
     * Взгляд камерой pose: где точка сцены в кадре, в точках кадра, и как она далеко вдоль оси камеры, м.
     * @param {Pose} pose
     * @returns {Eye}
     */
    eye(pose) {
      const camera = lens(pose, view.near);
      const seen = new THREE.Vector3();
      return (point) => {
        seen.set(...point).applyMatrix4(camera.matrixWorldInverse);
        const far = -seen.z;
        seen.applyMatrix4(camera.projectionMatrix);
        return [((seen.x + 1) / 2) * W, ((1 - seen.y) / 2) * H, far];
      };
    },
    /**
     * Проход «кто где» камерой pose на секунде seconds: что видно в каждой точке прямоугольника area кадра (слева,
     * сверху, справа, снизу — точки кадра) — номер предмета сцены с единицы (0 — пусто) и как он далеко, м. Падающий
     * снег и дождь не в счёт: они не предметы.
     * @param {Pose} pose
     * @param {number} seconds
     * @param {[number, number, number, number]} area
     * @returns {Whom}
     */
    whom(pose, seconds, area) {
      if (!renderer || !world) throw new Error('сцена уже освобождена');
      weather?.(seconds, pose);
      const [left, top] = [Math.max(0, Math.floor(area[0])), Math.max(0, Math.floor(area[1]))];
      const [right, bottom] = [Math.min(W, Math.ceil(area[2])), Math.min(H, Math.ceil(area[3]))];
      const [width, height] = [Math.max(0, right - left), Math.max(0, bottom - top)];
      const bytes = new Uint8Array(width * height * 4);
      if (width > 0 && height > 0) {
        plain ??= new THREE.WebGLRenderTarget(W, H, { samples: 0 });
        whose ??= tagged(world);
        const background = world.background;
        const clear = renderer.getClearColor(new THREE.Color());
        const alpha = renderer.getClearAlpha();
        world.background = null;
        whose.wear(true);
        renderer.setRenderTarget(plain);
        renderer.setClearColor(0, 0);
        renderer.clear();
        renderer.render(world, lens(pose, view.near));
        renderer.readRenderTargetPixels(plain, left, H - bottom, width, height, bytes);
        renderer.setRenderTarget(null);
        renderer.setClearColor(clear, alpha);
        whose.wear(false);
        world.background = background;
      }
      return (x, y) => {
        const [col, row] = [Math.floor(x) - left, bottom - 1 - Math.floor(y)]; // строки цели — снизу вверх
        if (col < 0 || row < 0 || col >= width || row >= height) return null;
        const p = 4 * (row * width + col);
        return { thing: bytes[p] * 256 + bytes[p + 1], far: ((bytes[p + 2] * 256 + bytes[p + 3]) / WHOSE_MAX) * FAR };
      };
    },
    /**
     * Где точка сцены в кадре камерой pose, в точках кадра.
     * @param {Pose} pose
     * @param {[number, number, number]} point
     * @returns {[number, number]}
     */
    project(pose, point) {
      const seen = new THREE.Vector3(...point).project(lens(pose, view.near));
      return [((seen.x + 1) / 2) * W, ((1 - seen.y) / 2) * H];
    },
  };
}

/**
 * Камера плана.
 * @param {Pose} pose
 * @param {number} near
 */
function lens(pose, near) {
  const camera = new THREE.PerspectiveCamera(pose.fov, W / H, near, FAR);
  camera.position.set(...pose.at);
  camera.lookAt(...pose.look);
  camera.updateMatrixWorld();
  return camera;
}

/**
 * Наряды сцены для проходов комикса: своё; у каждой сетки свой плоский цвет, красная часть силуэта — чистый красный
 * (KEPT), хлопья снега и струи дождя — белые (FLAKE); нормали, они спрятаны. Плоские цвета не бывают ни чёрными, как фон, ни белыми,
 * ни чисто красными: каналы — в пределах FLAT.
 * @param {THREE.Scene} scene
 */
function flatten(scene) {
  /** @type {[THREE.Mesh, THREE.Material | THREE.Material[], THREE.Material][]} */
  const meshes = [];
  /** @type {[THREE.Points | THREE.Mesh, THREE.Material | THREE.Material[], THREE.Material][]} */
  const flakes = [];
  const normals = new THREE.MeshNormalMaterial({ side: THREE.DoubleSide });
  /** @type {THREE.Material[]} */
  const made = [normals];
  scene.traverse((object) => {
    if (object instanceof THREE.Mesh && object.userData.flake) {
      const flat = new THREE.MeshBasicMaterial({ color: reserved(FLAKE), toneMapped: false, side: THREE.DoubleSide });
      made.push(flat);
      flakes.push([object, object.material, flat]); // струи дождя — хлопья: бумага без контура
    } else if (object instanceof THREE.Mesh) {
      const n = Math.imul(meshes.length + 1, 2654435761) >>> 0;
      const channel = (/** @type {number} */ shift) => (FLAT[0] + (((n >>> shift) & 255) * (FLAT[1] - FLAT[0])) / 255) / 255;
      const color = object.userData.red ? reserved(KEPT) : new THREE.Color().setRGB(channel(16), channel(8), channel(0), THREE.SRGBColorSpace);
      const flat = new THREE.MeshBasicMaterial({ color, toneMapped: false, side: THREE.DoubleSide });
      made.push(flat);
      meshes.push([object, object.material, flat]);
    }
    if (object instanceof THREE.Points && object.material instanceof THREE.PointsMaterial) {
      const flat = new THREE.PointsMaterial({ color: reserved(FLAKE), size: object.material.size, toneMapped: false });
      made.push(flat);
      flakes.push([object, object.material, flat]);
    }
  });
  return {
    /** @param {'own' | 'ids' | 'normals'} kind */
    wear(kind) {
      for (const [mesh, own, flat] of meshes) mesh.material = kind === 'own' ? own : kind === 'ids' ? flat : normals;
      for (const [points, own, flat] of flakes) {
        points.material = kind === 'ids' ? flat : own;
        points.visible = kind !== 'normals';
      }
    },
    dispose() {
      for (const material of made) material.dispose();
    },
  };
}

/**
 * Наряд прохода «кто где»: у каждой сетки — материал с номером её предмета; хлопья спрятаны.
 * @param {THREE.Scene} scene
 */
function tagged(scene) {
  /** @type {[THREE.Mesh, THREE.Material | THREE.Material[], THREE.Material][]} */
  const meshes = [];
  /** @type {THREE.Object3D[]} */
  const flakes = [];
  /** @type {Map<number, THREE.ShaderMaterial>} */
  const made = new Map();
  scene.traverse((object) => {
    if (object.userData.flake) flakes.push(object); // струи дождя — не предмет
    else if (object instanceof THREE.Mesh) {
      const who = /** @type {number} */ (object.userData.thing ?? 0);
      let material = made.get(who);
      if (!material) {
        material = new THREE.ShaderMaterial({
          uniforms: { who: { value: who }, reach: { value: FAR } },
          vertexShader: WHOSE_VERTEX,
          fragmentShader: WHOSE_FRAGMENT,
          side: THREE.DoubleSide,
        });
        made.set(who, material);
      }
      meshes.push([object, object.material, material]);
    }
    if (object instanceof THREE.Points) flakes.push(object);
  });
  return {
    /** @param {boolean} on */
    wear(on) {
      for (const [mesh, own, tag] of meshes) mesh.material = on ? tag : own;
      for (const points of flakes) points.visible = !on;
    },
    dispose() {
      for (const material of made.values()) material.dispose();
    },
  };
}

/**
 * Цвет, который проход предметов отдаёт байтами value (RGBA одним числом, как в ImageData).
 * @param {number} value
 */
function reserved(value) {
  const [r, g, b] = new Uint8Array(new Uint32Array([value]).buffer);
  return new THREE.Color().setRGB(r / 255, g / 255, b / 255, THREE.SRGBColorSpace);
}

/**
 * Прочитать кадр видеокарты в буфер RGBA.
 * @param {Uint8Array | Uint8ClampedArray} into
 */
function read(into) {
  if (!renderer) throw new Error('видеокарта не открыта');
  const gl = renderer.getContext();
  gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, into);
}

/**
 * Поставить построенный предмет на место: предмет той стороны улицы (across) построен фасадом к +z и отражается по z
 * в плоскости своего front — там же, где его габариты считает Python.
 * @param {THREE.Object3D} built
 * @param {Thing} thing
 */
export function place(built, thing) {
  if (!thing.across) return built;
  built.scale.z = -1;
  built.position.z = 2 * /** @type {number} */ (thing.front);
  return built;
}

/** Освободить сцену: всё, что она заняла на видеокарте. */
export function release() {
  flat?.dispose();
  flat = undefined;
  whose?.dispose();
  whose = undefined;
  if (!world) return;
  for (const thing of owned(world)) thing.dispose();
  world = undefined;
  weather = undefined;
  unlit = undefined;
}

/**
 * Что под root занимает видеокарту: геометрии, материалы, их текстуры и свет с картой теней.
 * @param {THREE.Object3D} root
 */
export function owned(root) {
  /** @type {Set<{ dispose: () => void }>} */
  const found = new Set();
  root.traverse((object) => {
    if (object instanceof THREE.Mesh || object instanceof THREE.Points || object instanceof THREE.InstancedMesh) {
      found.add(object.geometry);
      for (const material of [object.material].flat()) {
        found.add(material);
        for (const value of Object.values(material)) if (value instanceof THREE.Texture) found.add(value);
      }
    }
    if (object instanceof THREE.Light) found.add(object); // и карту теней
  });
  return found;
}

/** Сколько всего сейчас занято на видеокарте: так проверяют, что освобождение ничего не забыло. */
export function memory() {
  return renderer ? { ...renderer.info.memory } : null;
}

/**
 * @param {Thing} thing
 * @param {Kit} kit
 * @returns {Promise<THREE.Object3D>}
 */
async function build(thing, kit) {
  /** @type {{ build: (thing: Thing, kit: Kit) => THREE.Object3D }} */
  const library = await import(`./kinds/${thing.kind}.js`);
  return library.build(thing, kit);
}

function makeRenderer() {
  const made = new THREE.WebGLRenderer({ canvas: makeCanvas(W, H), antialias: true, preserveDrawingBuffer: true });
  made.setSize(W, H, false);
  made.toneMapping = THREE.ACESFilmicToneMapping;
  made.shadowMap.enabled = true;
  made.shadowMap.type = THREE.PCFSoftShadowMap;
  return made;
}

/**
 * Где сцена: углы всех частей всех предметов.
 * @param {Thing[]} things
 */
export function bounds(things) {
  const box = new THREE.Box3();
  for (const thing of things) {
    const mirror = thing.across ? 2 * /** @type {number} */ (thing.front) : null; // отражённый по z в плоскости front
    for (const [x0, y0, z0, x1, y1, z1] of Object.values(thing.parts)) {
      box.expandByPoint(new THREE.Vector3(x0, y0, mirror === null ? z0 : mirror - z0));
      box.expandByPoint(new THREE.Vector3(x1, y1, mirror === null ? z1 : mirror - z1));
    }
  }
  return box;
}

/**
 * Луна или солнце над серединой сцены; солнце бросает тени на всю сцену.
 * @param {(typeof TIMES)['night']['source']} spec
 * @param {THREE.Box3} box
 */
function source(spec, box) {
  const middle = box.getCenter(new THREE.Vector3());
  const light = new THREE.DirectionalLight(spec.color, spec.power);
  light.position.copy(middle).add(new THREE.Vector3(...spec.from));
  light.add(light.target); // цель — середина сцены: от света до неё обратно его сдвиг
  light.target.position.set(-spec.from[0], -spec.from[1], -spec.from[2]);
  if (spec.shadow) {
    const size = box.getSize(new THREE.Vector3());
    const reach = Math.max(size.x, size.z) / 2;
    light.castShadow = true;
    light.shadow.mapSize.set(SUN_SHADOW.map, SUN_SHADOW.map);
    light.shadow.radius = SUN_SHADOW.radius;
    light.shadow.bias = SUN_SHADOW.bias;
    Object.assign(light.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 1, far: SUN_SHADOW.far });
  }
  return light;
}

/**
 * Идёт снег: хлопья над сценой падают с одной скоростью; где хлопок на секунде seconds, знает только его зерно.
 * @param {THREE.Scene} scene
 * @param {THREE.Box3} box
 */
function snowfall(scene, box) {
  const next = chance('snowfall');
  const start = new Float32Array(SNOWFALL.flakes * 3);
  for (let i = 0; i < SNOWFALL.flakes; i++) {
    start[i * 3] = box.min.x + next() * (box.max.x - box.min.x);
    start[i * 3 + 1] = next() * SNOWFALL.height;
    start[i * 3 + 2] = box.min.z + next() * (box.max.z - box.min.z);
  }
  const geometry = new THREE.BufferGeometry();
  const place = new THREE.Float32BufferAttribute(start.slice(), 3);
  geometry.setAttribute('position', place);
  scene.add(new THREE.Points(geometry, new THREE.PointsMaterial({ color: SNOWFALL.tone, size: SNOWFALL.size })));
  return (/** @type {number} */ seconds) => {
    for (let i = 0; i < SNOWFALL.flakes; i++) {
      const y = start[i * 3 + 1] - seconds * SNOWFALL.fall;
      place.setY(i, ((y % SNOWFALL.height) + SNOWFALL.height) % SNOWFALL.height);
    }
    place.needsUpdate = true;
  };
}

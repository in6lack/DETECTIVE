// Дождь (docs/ARCHIVE/TZ-rain.md, ФТ-3): косые струи бумагой поверх кадра, как хлопья снега. Струи лежат кусками мира —
// квадратными столбами cell вокруг камеры на reach; в каждом куске они от его зерна, поэтому при ходе камеры не едут
// вместе с ней, а при каждом прогоне те же. Где струя на секунде seconds, знает только её зерно и время.
import * as THREE from 'three';
import { H } from '../kit.js';
import { chance } from './common.js';

/** @import { Pose, Rain } from '../types.js' */

const CORNERS = [[0, -1], [0, 1], [3, 1], [0, -1], [3, 1], [3, -1]]; // два треугольника полоски: конец струи и сторона

/**
 * Струи вокруг камеры pose на секунде seconds: по шесть чисел на струю — нижний конец, затем верхний. floor — низ
 * сцены: дождь от него на height вверх.
 * @param {Rain} rain
 * @param {number} floor
 * @param {number} seconds
 * @param {Pose} pose
 */
export function streaks(rain, floor, seconds, pose) {
  const slant = THREE.MathUtils.degToRad(rain.slant);
  const [along, down] = [Math.sin(slant), Math.cos(slant)]; // струя летит к +x и вниз
  const [cx, , cz] = pose.at;
  const camera = new THREE.Vector3(...pose.at);
  const each = Math.round(rain.density * rain.cell * rain.cell * rain.height);
  const wrap = (/** @type {number} */ value, /** @type {number} */ size) => ((value % size) + size) % size;
  const out = [];
  const middle = new THREE.Vector3();
  for (let ix = Math.floor((cx - rain.reach) / rain.cell); ix <= Math.floor((cx + rain.reach) / rain.cell); ix++)
    for (let iz = Math.floor((cz - rain.reach) / rain.cell); iz <= Math.floor((cz + rain.reach) / rain.cell); iz++) {
      const next = chance(`rain ${ix} ${iz}`);
      for (let k = 0; k < each; k++) {
        const x = ix * rain.cell + wrap(next() * rain.cell + rain.speed * along * seconds, rain.cell);
        const y = floor + wrap(next() * rain.height - rain.speed * down * seconds, rain.height);
        const z = iz * rain.cell + next() * rain.cell;
        const [tx, ty] = [x - rain.length * along, y + rain.length * down];
        if (middle.set((x + tx) / 2, (y + ty) / 2, z).distanceTo(camera) < rain.clear) continue;
        out.push(x, y, z, tx, ty, z);
      }
    }
  return new Float32Array(out);
}

/**
 * Идёт дождь: сетка струй — полосок, повёрнутых к камере, толщиной width_px точек кадра на любом расстоянии, как
 * перо: дальняя струя тоньше точки рвалась бы пунктиром. На каждом кадре они строятся заново.
 * Помечена как хлопья (userData.flake): комикс рисует её бумагой без контура, проход «кто где» её не видит. В проходе
 * света её быть не должно (mesh — чтобы сцена её там спрятала): смягчение света размазало бы струю серой каймой.
 * @param {THREE.Scene} scene
 * @param {Rain} rain
 * @param {THREE.Box3} box
 */
export function rainfall(scene, rain, box) {
  const most = (Math.ceil((2 * rain.reach) / rain.cell) + 1) ** 2 * Math.round(rain.density * rain.cell * rain.cell * rain.height);
  const place = new THREE.Float32BufferAttribute(new Float32Array(most * 18), 3); // два треугольника на струю
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', place);
  const shade = new THREE.Color().setRGB(rain.tone, rain.tone, rain.tone, THREE.SRGBColorSpace);
  const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: shade, side: THREE.DoubleSide }));
  mesh.frustumCulled = false; // струи строятся вокруг камеры заново на каждом кадре
  mesh.userData.flake = true;
  scene.add(mesh);
  const side = new THREE.Vector3();
  const look = new THREE.Vector3();
  const along = new THREE.Vector3();
  /** @param {number} seconds @param {Pose} pose */
  const update = (seconds, pose) => {
    const lines = streaks(rain, box.min.y, seconds, pose);
    look.set(...pose.look).sub(new THREE.Vector3(...pose.at));
    const slant = THREE.MathUtils.degToRad(rain.slant);
    along.set(-Math.sin(slant), Math.cos(slant), 0); // от нижнего конца к верхнему
    side.crossVectors(along, look);
    if (side.lengthSq() === 0) side.set(1, 0, 0); // камера смотрит вдоль струй
    side.normalize();
    look.normalize();
    const pixel = (2 * Math.tan(THREE.MathUtils.degToRad(pose.fov) / 2)) / H; // метров на точку кадра на метре дали
    const [cx, cy, cz] = pose.at;
    const array = /** @type {Float32Array} */ (place.array);
    const count = lines.length / 6;
    for (let i = 0; i < count; i++) {
      const p = i * 6; // даль середины струи вдоль оси камеры
      const far = ((lines[p] + lines[p + 3]) / 2 - cx) * look.x + ((lines[p + 1] + lines[p + 4]) / 2 - cy) * look.y + (lines[p + 2] - cz) * look.z;
      const half = (rain.width_px / 2) * pixel * Math.abs(far);
      CORNERS.forEach(([end, sign], k) => {
        const [from, to] = [p + end, i * 18 + k * 3];
        array[to] = lines[from] + sign * half * side.x;
        array[to + 1] = lines[from + 1] + sign * half * side.y;
        array[to + 2] = lines[from + 2] + sign * half * side.z;
      });
    }
    geometry.setDrawRange(0, count * 6);
    place.needsUpdate = true;
  };
  return { mesh, update };
}

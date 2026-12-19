// Настольная лампа (docs/TZ/room.md, ФТ-3): подставка, ножка, лампочка под узким колпаком. Горящая светит из лампочки
// во все стороны и бросает чёткие тени: колпак над ней — тоже, на потолок.
import * as THREE from 'three';
import { INK, glow, grey } from '../common.js';

/** @import { Box, Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const ROUND = 24;
const UNLIT = { tone: 0.7, shine: 0.3 }; // тёмная лампочка
const SHADE = 0.2; // тон колпака: тёмный металл
const NARROW = 0.5; // верх колпака — такая доля его низа

/**
 * @typedef {{ power: number, reach: number, decay: number, map: number, bias: number, near: number, glow: number }} Light
 */

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const { foot, stem, bulb, shade } = thing.parts;
  const light = /** @type {Light} */ (thing.light);
  group.add(round(foot, grey(INK), 1));
  group.add(round(stem, grey(INK), 1));
  const lamp = new THREE.Mesh(
    new THREE.SphereGeometry((bulb[3] - bulb[0]) / 2, ROUND, ROUND / 2),
    thing.lit ? glow(kit.warm, light.glow) : grey(UNLIT.tone, UNLIT.shine),
  );
  const middle = /** @type {[number, number, number]} */ ([0, 1, 2].map((axis) => (bulb[axis] + bulb[axis + 3]) / 2));
  lamp.position.set(...middle);
  lamp.name = 'bulb'; // вокруг света: тени не бросает, иначе лампа затенила бы всё
  group.add(lamp);
  group.add(round(shade, grey(SHADE, 0.3), NARROW, true));
  if (thing.lit) {
    const point = new THREE.PointLight(kit.warm, light.power, light.reach, light.decay);
    point.position.set(...middle);
    point.castShadow = true;
    point.shadow.mapSize.set(light.map, light.map);
    point.shadow.bias = light.bias;
    point.shadow.camera.near = light.near;
    group.add(point);
  }
  return group;
}

/**
 * Круглая часть по габариту box: цилиндр или усечённый конус — верх шириной top низа; open — без донца и крышки, как
 * колпак. Бросает и принимает тени.
 * @param {Box} box
 * @param {THREE.Material} material
 * @param {number} top
 * @param {boolean} [open]
 */
function round(box, material, top, open = false) {
  const [x0, y0, z0, x1, y1, z1] = box;
  const radius = (x1 - x0) / 2;
  if (open) material.side = THREE.DoubleSide;
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius * top, radius, y1 - y0, ROUND, 1, open), material);
  mesh.position.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

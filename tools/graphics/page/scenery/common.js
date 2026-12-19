// Общее для предметов сцены: материалы по тону, коробки по габаритам, снег на уступах, случайность от имени.
import * as THREE from 'three';
import { random } from '../kit.js';

/** @import { Box, Thing, Wet } from '../types.js' */

export const SNOW = 0.95; // тон снега
export const SNOW_CAP = 0.06; // толщина снега на уступе, м
export const INK = 0.03; // тон чёрного: рамы, столб, силуэты
export const STONE = 0.42; // тон камня: подоконники, перемычки

/**
 * Что нужно предмету от сцены: тёплый цвет огней, лежит ли снег, ночь ли, мокрая ли земля, холст для надписей.
 * @typedef {{ warm: THREE.Color, lying: boolean, night: boolean, wet: Wet | null, canvas: (width: number, height: number) => HTMLCanvasElement }} Kit
 */

/**
 * Серый материал: тон от чёрного 0 до белого 1, блеск от матового 0.
 * @param {number} tone
 * @param {number} [shine]
 */
export function grey(tone, shine = 0) {
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color().setRGB(tone, tone, tone, THREE.SRGBColorSpace),
    roughness: 1 - 0.9 * shine,
    metalness: 0.3 * shine,
  });
}

/**
 * Земля — мостовая, тротуар, бордюр: камень тона tone; мокрая — темнее и блестит, огни дают на ней блики сами.
 * @param {number} tone
 * @param {Kit} kit
 */
export function ground(tone, kit) {
  return kit.wet ? grey(tone * kit.wet.darken, kit.wet.shine) : grey(tone);
}

/**
 * Огонь: светится тёплым цветом с силой power.
 * @param {THREE.Color} warm
 * @param {number} power
 */
export function glow(warm, power) {
  return new THREE.MeshStandardMaterial({ color: warm, emissive: warm, emissiveIntensity: power, roughness: 0.5 });
}

/**
 * Коробка ровно по габариту; бросает и принимает тени.
 * @param {Box} box
 * @param {THREE.Material | THREE.Material[]} material
 */
export function block(box, material) {
  const [x0, y0, z0, x1, y1, z1] = box;
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0), material);
  mesh.position.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/**
 * Снег на уступе: тонкий слой поверх габарита, если снег лежит.
 * @param {THREE.Object3D} group
 * @param {Box} box
 * @param {Kit} kit
 */
export function cap(group, box, kit) {
  if (!kit.lying) return;
  const [x0, , z0, x1, y1, z1] = box;
  group.add(block([x0, y1, z0, x1, y1 + SNOW_CAP, z1], grey(SNOW)));
}

/**
 * Предмет, повёрнутый на прямой угол (машина, велосипед): его часть box в мире — в его собственных осях, перед к +x,
 * середина в нуле, низ на y = 0. Обратное тому, что делает Python (scenery._turned).
 * @param {Box} box
 * @param {Thing} thing
 * @returns {Box}
 */
export function unturn(box, thing) {
  const [ax, az] = /** @type {[number, number]} */ (thing.at);
  const base = /** @type {number} */ (thing.base);
  const turn = THREE.MathUtils.degToRad(/** @type {number} */ (thing.turn));
  const [c, s] = [Math.round(Math.cos(turn)), Math.round(Math.sin(turn))];
  const [x0, y0, z0, x1, y1, z1] = box;
  const xs = [(x0 - ax) * c - (z0 - az) * s, (x1 - ax) * c - (z1 - az) * s];
  const zs = [(x0 - ax) * s + (z0 - az) * c, (x1 - ax) * s + (z1 - az) * c];
  return [Math.min(...xs), y0 - base, Math.min(...zs), Math.max(...xs), y1 - base, Math.max(...zs)];
}

/**
 * Поставить построенное в собственных осях на место: повернуть на turn, как фигурку, и сдвинуть в at и на base.
 * @param {THREE.Object3D} built
 * @param {Thing} thing
 */
export function turned(built, thing) {
  const [x, z] = /** @type {[number, number]} */ (thing.at);
  built.rotation.y = THREE.MathUtils.degToRad(/** @type {number} */ (thing.turn));
  built.position.set(x, /** @type {number} */ (thing.base), z);
  return built;
}

/**
 * Случайные числа предмета: одно имя — одни и те же числа, в каком бы порядке ни рисовались предметы и планы.
 * @param {string} name
 */
export function chance(name) {
  let hash = 0x811c9dc5;
  for (const char of name) hash = Math.imul(hash ^ (char.codePointAt(0) ?? 0), 0x01000193);
  return random(hash >>> 0);
}

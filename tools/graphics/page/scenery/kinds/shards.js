// Осколки стекла на снегу: тёмные клинья, отражающие ночное небо, и среди них блики. Кучнее у стены, откуда упали;
// каждый чуть наклонён — на снегу лежит неровно и ловит свет по-своему.
import * as THREE from 'three';
import { chance } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const DARK = { color: 0x86919a, roughness: 0.15, metalness: 0.2 }; // стекло на белом видно тёмным, но не дырой
const GLINT = { color: 0xe8eef0, glow: 0xf4f1e8, night: 0.9, day: 0.35, every: 4 }; // блик — каждый every-й осколок
const LIFT = 0.008; // над снегом, чтобы не мерцало
const TILT = 0.35; // насколько угол осколка приподнят над снегом, доля его размера
const CROWD = 2; // кучность у стены: степень, в которую возводится случайная доля пути от стены

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const [[x0, z0], [x1, z1]] = /** @type {[[number, number], [number, number]]} */ (thing.area);
  const size = /** @type {number} */ (thing.size);
  const next = chance(thing.id);
  /** @type {[number[], number[]]} */
  const kinds = [[], []]; // тёмные и блики
  for (let i = 0; i < /** @type {number} */ (thing.count); i++) {
    const x = x0 + next() * (x1 - x0);
    const z = z0 + next() ** CROWD * (z1 - z0);
    const raised = Math.floor(next() * 3);
    const points = kinds[i % GLINT.every === 0 ? 1 : 0];
    for (let corner = 0; corner < 3; corner++) {
      const angle = next() * Math.PI * 2;
      const reach = size * (0.3 + next() * 0.7);
      const y = LIFT + (corner === raised ? next() * TILT * size : 0);
      points.push(x + Math.cos(angle) * reach, y, z + Math.sin(angle) * reach);
    }
  }
  const dark = new THREE.MeshStandardMaterial({ ...DARK, side: THREE.DoubleSide });
  const glint = new THREE.MeshStandardMaterial({
    color: GLINT.color,
    roughness: 0.05,
    metalness: 0.4,
    side: THREE.DoubleSide,
    emissive: GLINT.glow,
    emissiveIntensity: kit.night ? GLINT.night : GLINT.day,
  });
  [dark, glint].forEach((material, i) => {
    if (kinds[i].length === 0) return;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(kinds[i], 3));
    geometry.computeVertexNormals();
    const mesh = new THREE.Mesh(geometry, material);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);
  });
  return group;
}

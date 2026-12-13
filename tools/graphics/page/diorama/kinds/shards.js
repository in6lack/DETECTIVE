// Осколки стекла на снегу: блестящие треугольники.
import * as THREE from 'three';
import { chance } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const SHINE = { color: 0xdfe6ea, glow: 0x9aa4aa, night: 0.25, day: 0.1 };
const LIFT = 0.008;

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const [[x0, z0], [x1, z1]] = /** @type {[[number, number], [number, number]]} */ (thing.area);
  const size = /** @type {number} */ (thing.size);
  const next = chance(thing.id);
  /** @type {number[]} */
  const points = [];
  for (let i = 0; i < /** @type {number} */ (thing.count); i++) {
    const x = x0 + next() * (x1 - x0);
    const z = z0 + next() * (z1 - z0);
    for (let corner = 0; corner < 3; corner++) {
      const angle = next() * Math.PI * 2;
      const reach = size * (0.3 + next() * 0.7);
      points.push(x + Math.cos(angle) * reach, LIFT + next() * LIFT, z + Math.sin(angle) * reach);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
  geometry.computeVertexNormals();
  const material = new THREE.MeshStandardMaterial({
    color: SHINE.color,
    roughness: 0.08,
    metalness: 0.6,
    side: THREE.DoubleSide,
    emissive: SHINE.glow,
    emissiveIntensity: kit.night ? SHINE.night : SHINE.day,
  });
  group.add(new THREE.Mesh(geometry, material));
  return group;
}

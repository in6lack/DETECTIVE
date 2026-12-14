// Цепочка следов: вмятины в снегу по ломаной, левая и правая ступня по очереди.
import * as THREE from 'three';
import { chance } from '../common.js';

/** @import { Thing } from '../../types.js' */

const DENT = 0x9a9894; // тон вмятины на снегу
const SEGMENTS = 20;
const LIFT = 0.002; // над снегом, чтобы не мерцало
const JITTER = { place: 0.02, turn: 0.07 }; // сбивка шага, м и радианы

/**
 * Где ступни: x, z и направление, по порядку шагов.
 * @param {[number, number][]} path
 * @param {number} step
 * @param {number} side
 * @param {() => number} next
 */
export function steps(path, step, side, next) {
  /** @type {[number, number, number][]} */
  const out = [];
  let walked = step / 2;
  let foot = 0;
  for (let i = 1; i < path.length; i++) {
    const [ax, az] = path[i - 1];
    const [bx, bz] = path[i];
    const length = Math.hypot(bx - ax, bz - az);
    const [dx, dz] = [(bx - ax) / length, (bz - az) / length];
    for (; walked <= length; walked += step, foot++) {
      const off = (foot % 2 ? 1 : -1) * side;
      const x = ax + dx * walked - dz * off + (next() - 0.5) * JITTER.place;
      const z = az + dz * walked + dx * off + (next() - 0.5) * JITTER.place;
      out.push([x, z, Math.atan2(dz, dx) + (next() - 0.5) * JITTER.turn]);
    }
    walked -= length;
  }
  return out;
}

/** @param {Thing} thing */
export function build(thing) {
  const group = new THREE.Group();
  const [long, wide] = /** @type {[number, number]} */ (thing.size);
  const feet = steps(
    /** @type {[number, number][]} */ (thing.path),
    /** @type {number} */ (thing.step),
    /** @type {number} */ (thing.side),
    chance(thing.id),
  );
  const shape = new THREE.CircleGeometry(1, SEGMENTS);
  shape.rotateX(-Math.PI / 2);
  const dents = new THREE.InstancedMesh(
    shape,
    new THREE.MeshStandardMaterial({ color: DENT, roughness: 1, polygonOffset: true, polygonOffsetFactor: -2 }),
    feet.length,
  );
  dents.receiveShadow = true;
  const place = new THREE.Object3D();
  feet.forEach(([x, z, angle], i) => {
    place.position.set(x, LIFT, z);
    place.rotation.set(0, -angle, 0);
    place.scale.set(long / 2, 1, wide / 2);
    place.updateMatrix();
    dents.setMatrixAt(i, place.matrix);
  });
  group.add(dents);
  return group;
}

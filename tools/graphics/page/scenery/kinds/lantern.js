// Фонарь у двери: висит на тяге под козырьком или на кронштейне; сам фонарь — тот же, что у уличного, горит и бросает
// тени из своей середины: светит и на улицу, и в глубину двери.
import * as THREE from 'three';
import { INK, grey } from '../common.js';
import { head } from './lamp.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const ROUND = 8;

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const [rx0, ry0, rz0, rx1, ry1, rz1] = thing.parts.rod;
  if (ry1 > ry0) {
    const rod = new THREE.Mesh(new THREE.CylinderGeometry((rx1 - rx0) / 2, (rx1 - rx0) / 2, ry1 - ry0, ROUND), grey(INK));
    rod.position.set((rx0 + rx1) / 2, (ry0 + ry1) / 2, (rz0 + rz1) / 2);
    rod.castShadow = true;
    group.add(rod);
  }
  head(group, thing.parts.head, thing.parts.roof, Boolean(thing.lit), kit, 0);
  return group;
}

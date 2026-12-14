// Простое тело: столб тона tone.
import * as THREE from 'three';
import { grey } from '../common.js';

/** @import { Thing } from '../../types.js' */

const ROUND = 24; // граней по кругу

/** @param {Thing} thing */
export function build(thing) {
  const [x0, y0, z0, x1, y1, z1] = thing.parts.body;
  const mesh = new THREE.Mesh(
    new THREE.CylinderGeometry((x1 - x0) / 2, (x1 - x0) / 2, y1 - y0, ROUND),
    grey(thing.tone ?? 0, thing.shine),
  );
  mesh.position.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
  mesh.castShadow = mesh.receiveShadow = true;
  const group = new THREE.Group();
  group.add(mesh);
  return group;
}

// Витрина: цоколь, подоконник в снегу, рама и средники; за стеклом — темнота лавки.
import * as THREE from 'three';
import { INK, STONE, block, cap, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const INSIDE = 0.005; // темнота лавки — чуть за рамой

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const { riser, sill, ...frame } = thing.parts;
  const [x0, x1] = /** @type {[number, number]} */ (thing.x);
  const [y0, y1] = /** @type {[number, number]} */ (thing.y);
  const front = /** @type {number} */ (thing.front);
  const dark = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, y1 - y0), new THREE.MeshBasicMaterial({ color: 0x020202 }));
  dark.position.set((x0 + x1) / 2, (y0 + y1) / 2, front + INSIDE);
  group.add(dark);
  group.add(block(riser, grey(thing.tone ?? 0)));
  group.add(block(sill, grey(STONE)));
  cap(group, sill, kit);
  const ink = grey(INK);
  for (const box of Object.values(frame)) group.add(block(box, ink));
  return group;
}

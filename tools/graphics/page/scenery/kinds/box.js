// Простое тело: коробка тона tone.
import * as THREE from 'three';
import { block, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */

/** @param {Thing} thing */
export function build(thing) {
  const group = new THREE.Group();
  group.add(block(thing.parts.body, grey(thing.tone ?? 0, thing.shine)));
  return group;
}

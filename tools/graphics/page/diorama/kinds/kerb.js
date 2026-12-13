// Бордюр: каменная полоса между тротуаром и мостовой.
import * as THREE from 'three';
import { block, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */

/** @param {Thing} thing */
export function build(thing) {
  const group = new THREE.Group();
  const body = block(thing.parts.body, grey(thing.tone ?? 0));
  body.castShadow = false;
  group.add(body);
  return group;
}

// Тротуар: снег лежит — белый, нет — камень.
import * as THREE from 'three';
import { SNOW, block, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const body = block(thing.parts.body, grey(kit.lying ? SNOW : (thing.tone ?? 0)));
  body.castShadow = false;
  group.add(body);
  return group;
}

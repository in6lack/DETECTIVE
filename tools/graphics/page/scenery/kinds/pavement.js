// Тротуар: снег лежит — белый, нет — камень, мокрый или сухой.
import * as THREE from 'three';
import { SNOW, block, grey, ground } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const body = block(thing.parts.body, kit.lying ? grey(SNOW) : ground(thing.tone ?? 0, kit));
  body.castShadow = false;
  group.add(body);
  return group;
}

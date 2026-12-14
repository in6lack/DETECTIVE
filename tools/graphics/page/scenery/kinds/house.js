// Дом: тело и стена с проёмами — ровно по габаритам частей; снег на карнизе и на крыше.
import * as THREE from 'three';
import { block, cap, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const wall = grey(/** @type {number} */ (thing.tone));
  for (const [name, box] of Object.entries(thing.parts)) {
    if (name === 'cornice') continue;
    group.add(block(box, wall));
  }
  const cornice = thing.parts.cornice;
  const tone = /** @type {{ tone: number } | null} */ (thing.cornice);
  if (cornice && tone) {
    group.add(block(cornice, grey(tone.tone)));
    cap(group, cornice, kit);
  }
  cap(group, thing.parts.body, kit);
  return group;
}

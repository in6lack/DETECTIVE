// Дверь: закрытая — полотно с филёнками и ручкой; за ней глубина проёма — горит светом из лавки и даёт длинную тень
// на снег или темна. Части — из сборки Python: камера и обводка видят дверь там же, где она нарисована.
import * as THREE from 'three';
import { block, glow, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const LEAF = 0.16; // тон полотна
const PANEL = 0.2; // тон филёнок
const BACK_GLOW = 3; // как горит глубина
const BACK_DARK = 0.04; // тон глубины, когда в лавке темно
const SPOT = { power: 900, reach: 26, angle: 0.8, soft: 0.3, decay: 1.6, map: 2048, bias: -0.0004, radius: 3 };

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const [x0, x1] = /** @type {[number, number]} */ (thing.x);
  const height = /** @type {number} */ (thing.height);
  const back = /** @type {number} */ (thing.back);
  const front = /** @type {number} */ (thing.front);
  group.add(block(thing.parts.back, thing.lit ? glow(kit.warm, BACK_GLOW) : grey(BACK_DARK)));
  const middle = (x0 + x1) / 2;
  if (thing.parts.leaf) {
    group.add(block(thing.parts.leaf, grey(LEAF)));
    const width = (x1 - x0 - 0.3) / 2;
    for (const [low, high] of [[0.2, height * 0.42], [height * 0.52, height - 0.2]])
      for (const left of [x0 + 0.1, middle + 0.05])
        group.add(block([left, low, front, left + width, high, front + 0.03], grey(PANEL)));
  }
  if (thing.lit) {
    const spot = new THREE.SpotLight(kit.warm, SPOT.power, SPOT.reach, SPOT.angle, SPOT.soft, SPOT.decay);
    spot.position.set(middle, height * 0.9, back + 0.05);
    spot.target.position.set(middle, 0, front + 5);
    spot.castShadow = true;
    spot.shadow.mapSize.set(SPOT.map, SPOT.map);
    spot.shadow.bias = SPOT.bias;
    spot.shadow.radius = SPOT.radius;
    group.add(spot, spot.target);
  }
  return group;
}

// Окно на фасаде: стекло — тёмное или горящее, средник и перекладина, подоконник и перемычка в снегу.
import * as THREE from 'three';
import { INK, STONE, block, cap, glow, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const BURN = 2.2; // как горит окно
const DARK = { tone: 0.04, shine: 0.9 }; // тёмное стекло
const BAR = 0.06; // ширина средника

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const { pane, sill, lintel } = thing.parts;
  const glass = block(pane, thing.lit ? glow(kit.warm, BURN) : grey(DARK.tone, DARK.shine));
  glass.castShadow = false;
  group.add(glass);
  const [x0, y0, z0, x1, y1, z1] = pane;
  const ink = grey(INK);
  const x = (x0 + x1) / 2;
  const y = (y0 + y1) / 2;
  group.add(block([x - BAR / 2, y0, z0, x + BAR / 2, y1, z1 + BAR / 2], ink));
  group.add(block([x0, y - BAR / 2, z0, x1, y + BAR / 2, z1 + BAR / 2], ink));
  const stone = grey(STONE);
  for (const box of [sill, lintel]) {
    group.add(block(box, stone));
    cap(group, box, kit);
  }
  return group;
}

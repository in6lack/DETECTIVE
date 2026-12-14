// Уличный фонарь: столб, фонарь — горящий или тёмный, шапка в снегу; горящий светит и бросает тени.
import * as THREE from 'three';
import { INK, SNOW, glow, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const ROUND = 16;
const BURN = 4;
const UNLIT = { tone: 0.44, shine: 0.6 };
const LIGHT = { power: 30, reach: 11, decay: 2, map: 2048, bias: -0.001 };

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const [px0, , , px1, py1] = thing.parts.post;
  const [hx0, hy0, hz0, hx1, hy1, hz1] = thing.parts.head;
  const [x, z] = /** @type {[number, number]} */ (thing.at);
  const ink = grey(INK);
  const radius = (px1 - px0) / 2;
  const post = new THREE.Mesh(new THREE.CylinderGeometry(radius * 0.6, radius, py1, ROUND), ink);
  post.position.set(x, py1 / 2, z);
  post.castShadow = true;
  group.add(post);
  const half = (hx1 - hx0) / 2;
  const lantern = new THREE.Mesh(
    new THREE.BoxGeometry(half * 2, (hy1 - hy0) * 0.8, hz1 - hz0),
    thing.lit ? glow(kit.warm, BURN) : grey(UNLIT.tone, UNLIT.shine),
  );
  lantern.position.set(x, hy0 + (hy1 - hy0) * 0.4, z);
  group.add(lantern);
  const roof = new THREE.Mesh(new THREE.ConeGeometry(half * 1.6, (hy1 - hy0) * 0.25, 4), ink);
  roof.position.set(x, hy1 - (hy1 - hy0) * 0.1, z);
  roof.rotation.y = Math.PI / 4;
  roof.castShadow = true;
  group.add(roof);
  if (kit.lying) {
    const snow = new THREE.Mesh(new THREE.ConeGeometry(half * 1.4, (hy1 - hy0) * 0.14, 4), grey(SNOW));
    snow.position.set(x, hy1 + 0.01, z);
    snow.rotation.y = Math.PI / 4;
    group.add(snow);
  }
  if (thing.lit) {
    const light = new THREE.PointLight(kit.warm, LIGHT.power, LIGHT.reach, LIGHT.decay);
    light.position.set(x, hy0 + (hy1 - hy0) * 0.4, z + half * 1.5);
    light.castShadow = true;
    light.shadow.mapSize.set(LIGHT.map, LIGHT.map);
    light.shadow.bias = LIGHT.bias;
    group.add(light);
  }
  return group;
}

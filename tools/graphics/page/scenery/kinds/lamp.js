// Уличный фонарь: столб, фонарь — горящий или тёмный, шапка в снегу; горящий светит и бросает тени.
import * as THREE from 'three';
import { INK, SNOW, glow, grey } from '../common.js';

/** @import { Box, Thing } from '../../types.js' */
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
  const [x, z] = /** @type {[number, number]} */ (thing.at);
  const radius = (px1 - px0) / 2;
  const post = new THREE.Mesh(new THREE.CylinderGeometry(radius * 0.6, radius, py1, ROUND), grey(INK));
  post.position.set(x, py1 / 2, z);
  post.castShadow = true;
  group.add(post);
  head(group, thing.parts.head, thing.parts.roof, Boolean(thing.lit), kit, 1.5);
  return group;
}

/**
 * Сам фонарь по габариту box: стекло, горящее или тёмное, четырёхскатная шапка по габариту roof — углами по
 * диагоналям, — на ней снег; горящий светит и бросает тени из точки на ahead его полуширин перед стеклом.
 * @param {THREE.Group} group
 * @param {Box} box
 * @param {Box} roofBox
 * @param {boolean} lit
 * @param {Kit} kit
 * @param {number} ahead
 */
export function head(group, box, roofBox, lit, kit, ahead) {
  const [hx0, hy0, hz0, hx1, hy1, hz1] = box;
  const x = (hx0 + hx1) / 2;
  const z = (hz0 + hz1) / 2;
  const half = (hx1 - hx0) / 2;
  const lantern = new THREE.Mesh(
    new THREE.BoxGeometry(half * 2, (hy1 - hy0) * 0.8, hz1 - hz0),
    lit ? glow(kit.warm, BURN) : grey(UNLIT.tone, UNLIT.shine),
  );
  lantern.position.set(x, hy0 + (hy1 - hy0) * 0.4, z);
  group.add(lantern);
  const [rx0, ry0, , rx1, ry1] = roofBox;
  const roof = new THREE.Mesh(new THREE.ConeGeometry((rx1 - rx0) / 2 / Math.SQRT1_2, ry1 - ry0, 4), grey(INK));
  roof.position.set(x, (ry0 + ry1) / 2, z);
  roof.rotation.y = Math.PI / 4;
  roof.castShadow = true;
  group.add(roof);
  if (kit.lying) {
    const snow = new THREE.Mesh(new THREE.ConeGeometry(half * 1.4, (hy1 - hy0) * 0.14, 4), grey(SNOW));
    snow.position.set(x, hy1 + 0.01, z);
    snow.rotation.y = Math.PI / 4;
    group.add(snow);
  }
  if (lit) {
    const light = new THREE.PointLight(kit.warm, LIGHT.power, LIGHT.reach, LIGHT.decay);
    light.position.set(x, hy0 + (hy1 - hy0) * 0.4, z + half * ahead);
    light.castShadow = true;
    light.shadow.mapSize.set(LIGHT.map, LIGHT.map);
    light.shadow.bias = LIGHT.bias;
    group.add(light);
  }
}

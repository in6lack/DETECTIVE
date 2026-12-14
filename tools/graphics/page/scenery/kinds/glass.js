// Стекло витрины: светлее темноты за ним, чтобы пробоина читалась; пробоина — рваная звезда, от неё трещины.
import * as THREE from 'three';
import { chance } from '../common.js';

/** @import { Thing } from '../../types.js' */

const TONE = 0x5a6068; // стекло: светлее лавки за ним
const CRACK = 0xd8d6d0;
const CRACK_WIDTH = 0.014;
const RAYS = 11; // зубцов у пробоины
const JAG = [0.45, 1]; // внутренний и наружный радиус зубца, доли радиуса пробоины

/** @param {Thing} thing */
export function build(thing) {
  const group = new THREE.Group();
  const [x0, x1] = /** @type {[number, number]} */ (thing.x);
  const [y0, y1] = /** @type {[number, number]} */ (thing.y);
  const z = thing.parts.pane[5];
  const shape = new THREE.Shape([
    new THREE.Vector2(x0, y0),
    new THREE.Vector2(x1, y0),
    new THREE.Vector2(x1, y1),
    new THREE.Vector2(x0, y1),
  ]);
  const hole = /** @type {{ at: [number, number], radius: number, cracks: number } | null} */ (thing.hole);
  const next = chance(thing.id);
  if (hole) {
    const [cx, cy] = hole.at;
    const points = [];
    for (let i = 0; i < RAYS * 2; i++) {
      const angle = (i / (RAYS * 2)) * Math.PI * 2 + (next() - 0.5) * 0.2;
      const reach = hole.radius * (i % 2 ? JAG[0] + next() * 0.25 : JAG[1] - next() * 0.3);
      points.push(new THREE.Vector2(cx + Math.cos(angle) * reach, cy + Math.sin(angle) * reach));
    }
    shape.holes.push(new THREE.Path(points));
  }
  const pane = new THREE.Mesh(
    new THREE.ShapeGeometry(shape),
    new THREE.MeshStandardMaterial({ color: TONE, roughness: 0.12, metalness: 0.25 }),
  );
  pane.position.z = z;
  pane.receiveShadow = true;
  group.add(pane);
  if (hole) {
    const ink = new THREE.MeshBasicMaterial({ color: CRACK });
    const [cx, cy] = hole.at;
    for (let i = 0; i < hole.cracks; i++) {
      const angle = (i / hole.cracks) * Math.PI * 2 + (next() - 0.5) * 0.5;
      const start = hole.radius * 0.8;
      const reach = Math.min(x1 - x0, y1 - y0) * (0.25 + next() * 0.35);
      const [dx, dy] = [Math.cos(angle), Math.sin(angle)];
      // трещина кончается у рамы
      const room = Math.min(...[dx > 0 ? (x1 - cx) / dx : dx < 0 ? (x0 - cx) / dx : Infinity, dy > 0 ? (y1 - cy) / dy : dy < 0 ? (y0 - cy) / dy : Infinity]);
      const end = Math.min(start + reach, room - 0.02);
      if (end <= start) continue;
      const crack = new THREE.Mesh(new THREE.BoxGeometry(end - start, CRACK_WIDTH, 0.004), ink);
      const middle = (start + end) / 2;
      crack.position.set(cx + dx * middle, cy + dy * middle, z + 0.003);
      crack.rotation.z = angle;
      group.add(crack);
    }
  }
  return group;
}

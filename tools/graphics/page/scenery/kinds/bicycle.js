// Велосипед, лежащий на боку: колёса плашмя кольцами, рама трубками, седло, руль торчит вверх, педаль. Строится в
// собственных осях (перед к +x, рама к +z) по габаритам частей и ставится на место поворотом, как машина. Всё — тушью.
import * as THREE from 'three';
import { INK, block, grey, turned, unturn } from '../common.js';

/** @import { Box, Thing } from '../../types.js' */

const ROUND = 32; // граней у обода
const TUBE = 0.018; // радиус трубы рамы и руля, м
const SPOKES = 8; // спиц у колеса
const SPOKE = 0.004; // радиус спицы, м

/** @param {Box} box */
const middle = (box) => new THREE.Vector3((box[0] + box[3]) / 2, (box[1] + box[4]) / 2, (box[2] + box[5]) / 2);

/**
 * Труба от a до b.
 * @param {THREE.Vector3} a
 * @param {THREE.Vector3} b
 * @param {number} radius
 * @param {THREE.Material} material
 */
function tube(a, b, radius, material) {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, a.distanceTo(b), 8), material);
  mesh.position.copy(a).add(b).multiplyScalar(0.5);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), b.clone().sub(a).normalize());
  mesh.castShadow = true;
  return mesh;
}

/**
 * Колесо плашмя ровно по габариту: обод — кольцо толщиной в высоту габарита, спицы от оси.
 * @param {Box} box
 * @param {THREE.Material} material
 */
function wheel(box, material) {
  const [x0, y0, , x1, y1] = box;
  const thick = (y1 - y0) / 2;
  const reach = (x1 - x0) / 2;
  const centre = middle(box);
  const rim = new THREE.Mesh(new THREE.TorusGeometry(reach - thick, thick, 8, ROUND), material);
  rim.rotation.x = Math.PI / 2;
  rim.position.copy(centre);
  rim.castShadow = true;
  const spokes = [];
  for (let i = 0; i < SPOKES; i++) {
    const angle = (i / SPOKES) * Math.PI * 2;
    const end = centre.clone().add(new THREE.Vector3(Math.cos(angle), 0, Math.sin(angle)).multiplyScalar(reach - thick));
    spokes.push(tube(centre, end, SPOKE, material));
  }
  return [rim, ...spokes];
}

/** @param {Thing} thing */
export function build(thing) {
  const bike = new THREE.Group();
  const ink = grey(INK);
  /** @type {Record<string, Box>} */
  const local = Object.fromEntries(Object.entries(thing.parts).map(([name, box]) => [name, unturn(box, thing)]));
  for (const name of ['wheel-back', 'wheel-front']) {
    const [rim, ...spokes] = wheel(local[name], ink);
    rim.name = name;
    bike.add(rim, ...spokes);
  }
  // Рама — по габариту frame: задняя ось, каретка у педали, подседельный узел под седлом, рулевая у руля, передняя ось.
  const frame = local.frame;
  const y = (frame[1] + frame[4]) / 2;
  const at = (/** @type {number} */ x, /** @type {number} */ z) => new THREE.Vector3(x, y, z);
  const back = at(middle(local['wheel-back']).x, 0);
  const front = at(middle(local['wheel-front']).x, 0);
  const crank = at(middle(local.pedal).x, middle(local.pedal).z);
  const seat = at(middle(local.saddle).x, frame[5] - TUBE);
  const head = at(middle(local.bars).x, frame[5] - TUBE);
  const pipes = [[back, crank], [crank, seat], [seat, back], [seat, head], [crank, head], [head, front]];
  const tubes = pipes.map(([a, b]) => tube(a, b, TUBE, ink));
  tubes[0].name = 'frame';
  bike.add(...tubes);
  const saddle = block(local.saddle, ink);
  saddle.name = 'saddle';
  const grip = middle(local.bars); // руль — поперёк рамы, то есть вверх, и вынос к нему от рулевой
  const bars = tube(grip.clone().setY(local.bars[1] + TUBE), grip.clone().setY(local.bars[4] - TUBE), TUBE, ink);
  bars.name = 'bars';
  bike.add(tube(head, grip.clone().setY(y), TUBE, ink));
  const pedal = block(local.pedal, ink);
  pedal.name = 'pedal';
  bike.add(saddle, bars, pedal);
  const group = new THREE.Group();
  group.add(turned(bike, thing));
  return group;
}

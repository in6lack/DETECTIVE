// Сухое место на мокрой земле: где ночью стояла машина. Плоское пятно камня той земли, что под ним, но сухого —
// светлее мокрого вокруг. Край неровный, как высыхает лужа: контур дробится на короткие отрезки, и каждая точка
// сдвигается поперёк него не дальше ragged — от имени предмета, поэтому край одинаков при каждом прогоне.
import * as THREE from 'three';
import { chance, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */

const NOTCH = 0.08; // длина отрезка неровного края, м
const SMOOTH = 2; // сколько раз сдвиги сглаживаются с соседями: край — волной, а не пилой

/** @param {Thing} thing */
export function build(thing) {
  const group = new THREE.Group();
  const outline = /** @type {[number, number][]} */ (thing.outline);
  const ragged = /** @type {number} */ (thing.ragged);
  const next = chance(thing.id);
  /** @type {[number, number][]} */
  const edge = [];
  outline.forEach(([ax, az], i) => {
    const [bx, bz] = outline[(i + 1) % outline.length];
    const count = Math.max(1, Math.ceil(Math.hypot(bx - ax, bz - az) / NOTCH));
    for (let k = 0; k < count; k++) edge.push([ax + ((bx - ax) * k) / count, az + ((bz - az) * k) / count]);
  });
  let shift = edge.map(() => next() * 2 - 1);
  for (let pass = 0; pass < SMOOTH; pass++)
    shift = shift.map((s, i) => (shift[(i - 1 + shift.length) % shift.length] + 2 * s + shift[(i + 1) % shift.length]) / 4);
  const points = edge.map(([x, z], i) => {
    const [px, pz] = edge[(i - 1 + edge.length) % edge.length];
    const [nx, nz] = edge[(i + 1) % edge.length];
    const across = Math.hypot(nz - pz, nx - px) || 1; // поперёк контура: перпендикуляр к хорде соседей
    const r = shift[i] * ragged;
    return new THREE.Vector2(x + ((nz - pz) / across) * r, -(z - ((nx - px) / across) * r));
  });
  const geometry = new THREE.ShapeGeometry(new THREE.Shape(points));
  geometry.rotateX(-Math.PI / 2); // плоскость контура (x, −z) ложится на землю: точка (x, −z) → (x, 0, z)
  geometry.translate(0, thing.parts.patch[4], 0);
  const patch = new THREE.Mesh(geometry, grey(thing.tone ?? 0));
  patch.receiveShadow = true;
  group.add(patch);
  return group;
}

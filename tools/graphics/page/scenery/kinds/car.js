// Машина начала тридцатых — седан или лондонский кэб. Части приходят габаритами в мире; страница возвращает их в
// собственные оси машины (перед к +x), строит там и ставит машину на место поворотом, как фигурку. Фары не горят:
// ночью машина без огней. Запасное колесо сзади — в чехле его тона или шиной.
import * as THREE from 'three';
import { INK, block, grey, turned, unturn } from '../common.js';

/** @import { Box, Thing } from '../../types.js' */

const ROUND = 24; // граней у колеса и фары
const PAINT = 0.4; // блеск краски кузова
const GLASS = { tone: 0.55, shine: 0.8 };
const CHROME = { tone: 0.7, shine: 0.9 }; // радиатор, бампер, фары
const LEATHER = 0.12; // сложенный верх кэба
const HUB = 0.45; // колпак колеса — доля радиуса
const HUB_OUT = 0.002; // колпак выступает из шины, м: иначе его не видно

/**
 * Цилиндр ровно по габариту: ось — вдоль along.
 * @param {Box} box
 * @param {'x' | 'z'} along
 * @param {THREE.Material} material
 * @param {number} [share] радиус — доля половины габарита поперёк оси
 * @param {number} [out] насколько длиннее габарита по оси, с каждой стороны
 */
function drum(box, along, material, share = 1, out = 0) {
  const [x0, y0, z0, x1, y1, z1] = box;
  const length = (along === 'x' ? x1 - x0 : z1 - z0) + 2 * out;
  const radius = ((y1 - y0) / 2) * share;
  const geometry = new THREE.CylinderGeometry(radius, radius, length, ROUND);
  if (along === 'x') geometry.rotateZ(Math.PI / 2);
  else geometry.rotateX(Math.PI / 2);
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/**
 * Крыло ровно по габариту: полукруглая дуга над колесом от высоты оси, вдоль z — на ширину крыла.
 * @param {Box} box
 * @param {THREE.Material} material
 */
function wing(box, material) {
  const [x0, y0, z0, x1, , z1] = box;
  const reach = (x1 - x0) / 2;
  const geometry = new THREE.CylinderGeometry(reach, reach, z1 - z0, ROUND, 1, true, Math.PI / 2, Math.PI);
  geometry.rotateX(Math.PI / 2); // ось — вдоль z, дуга — верхней половиной
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set((x0 + x1) / 2, y0, (z0 + z1) / 2);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/** @param {Thing} thing */
export function build(thing) {
  const car = new THREE.Group();
  const paint = grey(/** @type {number} */ (thing.tone), PAINT);
  const shell = grey(/** @type {number} */ (thing.tone), PAINT);
  shell.side = THREE.DoubleSide; // крыло — тонкая дуга, видна с обеих сторон
  const tyre = grey(INK);
  const chrome = grey(CHROME.tone, CHROME.shine);
  const glass = grey(GLASS.tone, GLASS.shine);
  const spare = thing.spare === null ? tyre : grey(/** @type {number} */ (thing.spare));
  /** @type {Record<string, (box: Box) => THREE.Object3D | THREE.Object3D[]>} */
  const parts = {
    body: (box) => block(box, paint),
    bonnet: (box) => block(box, paint),
    cabin: (box) => block(box, paint),
    canopy: (box) => block(box, paint),
    platform: (box) => block(box, paint),
    wing: (box) => wing(box, shell),
    step: (box) => block(box, tyre),
    flag: (box) => block(box, tyre),
    hood: (box) => block(box, grey(LEATHER)),
    radiator: (box) => block(box, chrome),
    bumper: (box) => block(box, chrome),
    glass: (box) => block(box, glass),
    screen: (box) => block(box, glass),
    lamp: (box) => drum(box, 'x', chrome),
    spare: (box) => drum(box, 'x', spare),
    wheel: (box) => [drum(box, 'z', tyre), drum(box, 'z', chrome, HUB, HUB_OUT)], // шина и колпак
  };
  for (const [name, box] of Object.entries(thing.parts)) {
    const make = parts[name.split('-')[0]];
    if (!make) throw new Error(`${thing.id}: часть ${name} машине неизвестна`);
    const [part, ...more] = [make(unturn(box, thing))].flat(); // сама часть — по габариту, колпак колеса — сверх него
    part.name = name;
    car.add(part, ...more);
  }
  const group = new THREE.Group();
  group.add(turned(car, thing));
  return group;
}

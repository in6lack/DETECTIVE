// Комната первого этажа изнутри (docs/TZ/room.md, ФТ-1, ФТ-2): пол, стены и сплошной дом над потолком — ровно по
// габаритам частей; стены изнутри своего тона, снаружи — тона фасада; у окна подоконник и перемычка, как у окна
// фасада, а в проёме — штора. Свет из комнаты проходит сквозь штору: с улицы она светится там же, где светится изнутри,
// и темна в тех же тенях.
import * as THREE from 'three';
import { STONE, block, cap, grey } from '../common.js';

/** @import { Box, Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

// Какая грань коробки смотрит в комнату — в порядке граней BoxGeometry: +x, −x, +y, −y, +z, −z. Остальные — снаружи.
const INWARD = {
  floor: [false, false, true, false, false, false],
  upper: [false, false, false, true, false, false],
  back: [true, true, true, true, true, false],
  left: [true, false, true, true, true, true],
  right: [false, true, true, true, true, true],
  front: [false, false, false, false, false, true],
};

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const outside = grey(/** @type {number} */ (thing.tone));
  const inside = grey(/** @type {number} */ (thing.inside));
  const floor = grey(/** @type {number} */ (thing.floor));
  const stone = grey(STONE);
  for (const [name, box] of Object.entries(thing.parts)) {
    if (name === 'blind') continue;
    if (name === 'sill' || name === 'lintel') {
      group.add(block(box, stone));
      cap(group, box, kit);
      continue;
    }
    const faces = INWARD[/** @type {keyof typeof INWARD} */ (name.startsWith('front') ? 'front' : name)];
    const wall = name === 'floor' ? floor : inside;
    const mesh = block(box, faces.map((inward) => (inward ? wall : outside)));
    mesh.name = name;
    group.add(mesh);
  }
  cap(group, thing.parts.upper, kit);
  const blind = thing.parts.blind;
  if (blind) group.add(curtain(blind, /** @type {number} */ (thing.cloth)));
  return group;
}

/**
 * Штора — одно полотно посередине своего габарита, лицом в комнату (−z). Свет она считает одинаково с обеих сторон,
 * как будто смотрит в комнату: с улицы видно то, что прошло сквозь ткань, — свет лампы и тени людей в комнате, — а
 * свет улицы на неё не падает. Тени бросает: свет лампы на улицу идёт только сквозь неё.
 * @param {Box} box
 * @param {number} tone
 */
export function curtain(box, tone) {
  const [x0, y0, z0, x1, y1, z1] = box;
  const geometry = new THREE.PlaneGeometry(x1 - x0, y1 - y0);
  geometry.rotateY(Math.PI);
  const material = grey(tone);
  material.side = THREE.DoubleSide;
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <normal_fragment_begin>', THROUGH);
  };
  material.customProgramCacheKey = () => 'blind';
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  mesh.name = 'blind';
  return mesh;
}

// Нормаль полотна без поворота к камере: у двусторонней ткани three.js разворачивает её к зрителю, а свет сквозь ткань
// приходит с той стороны, куда она смотрит, — из комнаты.
export const THROUGH = THREE.ShaderChunk.normal_fragment_begin.replace('normal *= faceDirection;', '');

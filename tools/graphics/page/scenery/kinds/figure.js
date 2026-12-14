// Фигурка: силуэт из шапки канала (series/drawings/parts.svg), выдавленный на толщину; стоит ногами в at на высоте
// base и бросает тень. Цвета — силуэта: чёрное и серое, у Лазара — красный галстук; красные части помечены
// (userData.red) — комикс оставляет их красными.
import * as THREE from 'three';
import { SVGLoader } from 'three/addons/loaders/SVGLoader.js';

/** @import { Thing } from '../../types.js' */

const LAYER = 0.002; // слой за слоем: детали силуэта чуть впереди тела

/** @param {Thing} thing */
export function build(thing) {
  const group = new THREE.Group();
  const loaded = new SVGLoader().parse(String(thing.svg));
  const depth = /** @type {number} */ (thing.depth);
  const body = new THREE.Group();
  const red = new Set(/** @type {string[]} */ (thing.red ?? [])); // красные краски силуэта, как записаны в нём
  loaded.paths.forEach((path, i) => {
    const style = /** @type {{ fill?: string } | undefined} */ (path.userData?.style);
    if (style?.fill === 'none') return; // штрих, а не заливка: в объём не идёт
    const material = new THREE.MeshStandardMaterial({ color: path.color, roughness: 0.6, side: THREE.DoubleSide });
    for (const shape of SVGLoader.createShapes(path)) {
      const mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false }), material);
      mesh.position.z = i * LAYER;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.userData.red = red.has(String(style?.fill ?? '').trim().toLowerCase());
      body.add(mesh);
    }
  });
  const bounds = new THREE.Box3().setFromObject(body);
  const scale = /** @type {number} */ (thing.height) / (bounds.max.y - bounds.min.y);
  body.scale.set(scale, -scale, 1); // у SVG y идёт вниз
  body.position.set(-((bounds.min.x + bounds.max.x) / 2) * scale, bounds.max.y * scale, -depth / 2);
  group.add(body);
  const [x, z] = /** @type {[number, number]} */ (thing.at);
  group.position.set(x, /** @type {number} */ (thing.base ?? 0), z); // низ силуэта: земля или подоконник
  group.rotation.y = THREE.MathUtils.degToRad(/** @type {number} */ (thing.turn));
  return group;
}

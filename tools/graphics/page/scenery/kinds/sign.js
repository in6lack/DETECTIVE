// Вывеска: тёмная доска, надпись шрифтом шапки; ночью чуть светится; снег на верхнем ребре.
import * as THREE from 'three';
import { DISPLAY } from '../../kit.js';
import { INK, block, cap, grey } from '../common.js';

/** @import { Thing } from '../../types.js' */
/** @import { Kit } from '../common.js' */

const TEXTURE = { width: 2048, px: 170 }; // ширина надписи в точках и кегль
const BOARD = '#16151a';
const LETTERS = '#e9e1cb';
const NIGHT_GLOW = 0.08;

/**
 * @param {Thing} thing
 * @param {Kit} kit
 */
export function build(thing, kit) {
  const group = new THREE.Group();
  const board = thing.parts.board;
  const [x0, y0, , x1, y1] = board;
  const height = Math.round((TEXTURE.width * (y1 - y0)) / (x1 - x0));
  const canvas = kit.canvas(TEXTURE.width, height);
  const g = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
  g.fillStyle = BOARD;
  g.fillRect(0, 0, canvas.width, canvas.height);
  if (thing.across) {
    g.translate(canvas.width, 0); // вывеску той стороны страница отражает по z: надпись пишется зеркально, читается прямо
    g.scale(-1, 1);
  }
  g.fillStyle = LETTERS;
  g.font = `${Math.min(TEXTURE.px, height * 0.7)}px "${DISPLAY}"`;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(String(thing.text), canvas.width / 2, canvas.height * 0.53, canvas.width * 0.94);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  const face = new THREE.MeshStandardMaterial({
    map: texture,
    roughness: 0.7,
    emissive: kit.night ? 0xffffff : 0x000000,
    emissiveMap: texture,
    emissiveIntensity: kit.night ? NIGHT_GLOW : 0,
  });
  const ink = grey(INK);
  group.add(block(board, [ink, ink, ink, ink, face, ink]));
  cap(group, board, kit);
  return group;
}

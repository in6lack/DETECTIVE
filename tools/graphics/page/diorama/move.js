// Ход камеры диорамы: та же формула, что в tools/src/detective/graphics/move.py; что они совпадают, проверяет общая
// таблица test/move.json.
import { clamp, lerp, smooth } from '../kit.js';

/** @import { Camera, Pose } from '../types.js' */

/**
 * Камера на кадре frame: от from к to с разгоном и торможением, ход кончается на кадре settle.
 * @param {Camera} camera
 * @param {number} frame
 * @returns {Pose}
 */
export function cameraAt(camera, frame) {
  const end = camera.to;
  if (end === null) return camera.from;
  const k = camera.settle > 0 ? smooth(clamp(frame / camera.settle)) : 1;
  const begin = camera.from;
  /** @type {(a: [number, number, number], b: [number, number, number]) => [number, number, number]} */
  const mix = (a, b) => [lerp(a[0], b[0], k), lerp(a[1], b[1], k), lerp(a[2], b[2], k)];
  return { at: mix(begin.at, end.at), look: mix(begin.look, end.look), fov: lerp(begin.fov, end.fov, k) };
}

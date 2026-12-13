// Картинка загадки — её сцена в объёме (docs/TZ/shorts.md): камера идёт по сцене; вид — диорама или комикс; поверх —
// секундомер таймера и надпись рубрики.
import { layoutCaption, writeCaption } from '../caption.js';
import { makeComic } from '../diorama/comic.js';
import { makeLook } from '../diorama/look.js';
import { cameraAt } from '../diorama/move.js';
import { show } from '../diorama/stage.js';
import { countdown, drawStopwatch } from '../diorama/stopwatch.js';
import { H, W } from '../kit.js';

/** @import { Draw, SceneView, Stage } from '../types.js' */

/**
 * @param {SceneView} view
 * @param {number} fps
 * @returns {Promise<Draw>}
 */
export async function open(view, fps) {
  const answer = await fetch(`/${view.scene}`);
  if (!answer.ok) throw new Error(`сцена не открылась: ${view.scene}`);
  const scene = /** @type {Stage} */ (await answer.json());
  const stage = await show(scene, view);
  const caption = view.caption === undefined ? null : layoutCaption(view.caption, view.smallest ?? 0);
  const look = view.look;
  /** @type {(g: CanvasRenderingContext2D, frame: number) => void} */
  let paint;
  if (look.kind === 'comic') {
    const comic = makeComic(look, scene.objects);
    const passes = { lit: new Uint8ClampedArray(W * H * 4), ids: new Uint32Array(W * H), normals: new Uint8ClampedArray(W * H * 4) };
    paint = (g, frame) => {
      const pose = cameraAt(view.camera, frame);
      stage.passes(pose, frame / fps, passes);
      comic(g, passes, frame, (point) => stage.project(pose, point));
    };
  } else {
    const diorama = makeLook(look);
    paint = (g, frame) => diorama(g, stage.render(cameraAt(view.camera, frame), frame / fps), frame);
  }
  const timer = view.events.find((e) => e.kind === 'timer');
  const stopwatch = view.stopwatch;
  if (timer && !stopwatch) throw new Error('у плана таймер, а секундомера в задании нет');
  return (g, frame) => {
    paint(g, frame);
    const state = timer ? countdown(frame, timer, fps) : null;
    if (state && stopwatch) drawStopwatch(g, stopwatch, [W, H], state);
    if (caption) writeCaption(g, caption);
  };
}

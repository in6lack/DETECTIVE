// Картинка загадки — её сцена в объёме (docs/TZ/shorts.md): камера идёт по сцене; вид — диорама или комикс; поверх —
// надпись рубрики.
import { layoutCaption, writeCaption } from '../caption.js';
import { makeComic } from '../diorama/comic.js';
import { makeLook } from '../diorama/look.js';
import { cameraAt } from '../diorama/move.js';
import { show } from '../diorama/stage.js';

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
    paint = (g, frame) => {
      const pose = cameraAt(view.camera, frame);
      comic(g, stage.render(pose, frame / fps), frame, (point) => stage.project(pose, point));
    };
  } else {
    const diorama = makeLook(look);
    paint = (g, frame) => diorama(g, stage.render(cameraAt(view.camera, frame), frame / fps), frame);
  }
  return (g, frame) => {
    paint(g, frame);
    if (caption) writeCaption(g, caption);
  };
}

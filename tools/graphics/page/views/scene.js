// Картинка загадки — её сцена в объёме (docs/TZ/shorts.md): камера идёт по сцене, поверх — надпись рубрики.
import { layoutCaption, writeCaption } from '../caption.js';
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
  const stage = await show(/** @type {Stage} */ (await answer.json()), view);
  const look = makeLook(view);
  const caption = view.caption === undefined ? null : layoutCaption(view.caption, view.smallest ?? 0);
  return (g, frame) => {
    look(g, stage.render(cameraAt(view.camera, frame), frame / fps), frame);
    if (caption) writeCaption(g, caption);
  };
}

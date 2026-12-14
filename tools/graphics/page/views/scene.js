// Картинка загадки — её сцена в объёме (docs/TZ/shorts.md): камера идёт по сцене; вид — диорама или комикс; поверх —
// красная обводка улики ответа, секундомер таймера и надпись рубрики. В сводке макет бледнеет до бумаги, проступает
// схема с подписями, и карандаш обводит улики ответа. До первого кадра вид проходит все кадры плана и отказывает, если
// надпись, подпись схемы или обводка выходит за кадр или в зону Shorts (ФТ-7), подписи наезжают друг на друга или на
// слова, или цель обводки закрыта другими предметами.
import { layoutCaption, writeCaption } from '../caption.js';
import { drawCircle, drawn, hiddenShare, onOval, outside, oval, reach, safe, stray } from '../diorama/circle.js';
import { makeComic, makeInked } from '../diorama/comic.js';
import { makeLook } from '../diorama/look.js';
import { cameraAt } from '../diorama/move.js';
import { show } from '../diorama/stage.js';
import { countdown, drawStopwatch, stopwatchBox } from '../diorama/stopwatch.js';
import { drawLabels, drawSchema, labelBoxes, layoutLabels, overlap, paperShare, schemaMarks } from '../diorama/summary.js';
import { H, TYPED, W, measurer } from '../kit.js';

/** @import { CircleLook, Draw, Event, Pose, SceneView, Stage, Target } from '../types.js' */

const CIRCLE_SEED = 211; // зерно дрожи карандаша; у каждой обводки плана — своё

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
  const summary = view.summary;
  const paper = view.events.find((e) => e.kind === 'paper');
  if (paper && !summary) throw new Error('у плана бумага сводки, а самой сводки в задании нет');
  /** @param {number} frame */
  const fade = (frame) => (paper ? paperShare(frame, paper) : 0);
  /** @type {(g: CanvasRenderingContext2D, frame: number) => void} */
  let paint;
  /** @type {(g: CanvasRenderingContext2D, frame: number) => void} */
  let words = () => {};
  /** @type {(point: [number, number]) => [number, number]} */
  let place = (point) => point; // точка кадра сцены — в точку кадра плана
  /** @type {(frame: number) => { what: string, box: [number, number, number, number] }[]} */
  let said = () => []; // где на кадре слова, что уже звучат
  /** @type {[number, number, number, number]} */
  let area = [0, 0, W, H]; // где рисунок плана
  if (look.kind === 'comic') {
    const comic = makeComic(look, scene.objects);
    const passes = { lit: new Uint8ClampedArray(W * H * 4), ids: new Uint32Array(W * H), normals: new Uint8ClampedArray(W * H * 4) };
    paint = (g, frame) => {
      stage.passes(cameraAt(view.camera, frame), frame / fps, passes);
      comic.art(g, passes, fade(frame));
    };
    words = (g, frame) => {
      const pose = cameraAt(view.camera, frame);
      comic.words(g, frame, (point) => stage.project(pose, point));
    };
    place = comic.toPanel;
    area = comic.inner;
    said = (frame) => {
      const pose = cameraAt(view.camera, frame);
      return comic.boxes(frame, (point) => stage.project(pose, point));
    };
  } else {
    const diorama = makeLook(look);
    // Бумага сводки у диорамы — рёбра тушью комикса по бумаге поверх макета.
    const inked = summary ? makeInked(summary.inker, summary.ink, summary.paper) : null;
    const passes = inked
      ? { lit: new Uint8ClampedArray(W * H * 4), ids: new Uint32Array(W * H), normals: new Uint8ClampedArray(W * H * 4) }
      : null;
    paint = (g, frame) => {
      const pose = cameraAt(view.camera, frame);
      diorama(g, stage.render(pose, frame / fps), frame);
      const k = fade(frame);
      if (k <= 0 || !inked || !passes) return;
      stage.passes(pose, frame / fps, passes);
      g.save();
      g.globalAlpha = k;
      g.drawImage(inked(passes, 1), 0, 0);
      g.restore();
    };
  }

  const circles = [...view.events.filter((e) => e.kind === 'circle'), ...(summary?.circles ?? [])].map((event, i) =>
    aimed(view, event, CIRCLE_SEED + i),
  );
  const labels = summary ? layoutLabels(summary, measurer(TYPED)) : [];
  /**
   * Овал цели на кадре плана камерой pose.
   * @param {Pose} pose
   * @param {Target} target
   * @param {CircleLook} rule
   */
  const ring = (pose, target, rule) => {
    const eye = stage.eye(pose);
    return oval(target.points.map((point) => place(/** @type {[number, number]} */ (eye(point).slice(0, 2)))), rule);
  };

  const timer = view.events.find((e) => e.kind === 'timer');
  const stopwatch = view.stopwatch;
  if (timer && !stopwatch) throw new Error('у плана таймер, а секундомера в задании нет');

  // Проверка до первого кадра: надписи — вне зон Shorts на каждом кадре, где видны; рубрика и секундомер стоят на месте.
  const room = safe(view.zones, W, H);
  /** @type {{ what: string, box: [number, number, number, number] }[]} */
  const fixed = [];
  if (caption) fixed.push({ what: `надпись рубрики «${caption.text}»`, box: caption.box });
  if (timer && stopwatch) fixed.push({ what: 'секундомер', box: stopwatchBox(stopwatch, [W, H]) });
  for (const { what, box } of fixed) {
    const off = outside(box, room, W, H);
    if (off) throw new Error(`${what}: ${off}`);
  }
  const strayWord = stray(0, view.length, said, room, [W, H], fps);
  if (strayWord) throw new Error(strayWord);

  // Подписи схемы — с бумаги до конца плана: в безопасной части кадра и на панели, не наезжают ни на надписи, ни на
  // знаки самой схемы, ни на обводки, начатые к этому кадру.
  for (let frame = paper?.start ?? view.length; frame < view.length; frame++) {
    const pose = cameraAt(view.camera, frame);
    const eye = stage.eye(pose);
    const placed = labelBoxes(labels, eye, place);
    const near = [...fixed, ...said(frame), ...(summary ? schemaMarks(summary, labels, eye, place) : [])];
    const rings = circles.filter(({ event }) => event.start <= frame).map((c) => ({ what: `обводку ${c.name}`, ring: ring(pose, c.target, c.rule) }));
    for (const [i, { what, box }] of placed.entries()) {
      const where = `${what}, кадр ${frame} (${(frame / fps).toFixed(2)} с от начала плана)`;
      const off = outside(box, room, W, H);
      if (off) throw new Error(`${where}: ${off}`);
      if (box[0] < area[0] || box[1] < area[1] || box[2] > area[2] || box[3] > area[3])
        throw new Error(`${where}: выходит за панель`);
      const hit = [...placed.slice(i + 1), ...near].find((other) => overlap(box, other.box));
      if (hit) throw new Error(`${where}: наезжает на ${hit.what}`);
      const circled = rings.find((other) => onOval(box, other.ring));
      if (circled) throw new Error(`${where}: наезжает на ${circled.what}`);
    }
  }

  // На каждом кадре от начала обводки до конца плана овал со штрихом — в кадре и вне зон
  // Shorts, цель закрыта другими предметами не больше доли hidden. Закрытость на кадрах с той же камерой — один раз.
  const numbers = new Map(scene.objects.map((thing, i) => [thing.id, i + 1]));
  for (const { event, name, target, rule } of circles) {
    const oval = (/** @type {number} */ frame) => [
      { what: `обводка ${name}: овал`, box: reach(ring(cameraAt(view.camera, frame), target, rule)) },
    ];
    const off = stray(event.start, view.length, oval, room, [W, H], fps);
    if (off) throw new Error(off);
    const own = new Set(target.own.map((id) => numbers.get(id) ?? 0));
    const checked = new Set();
    for (let frame = event.start; frame < view.length; frame++) {
      const pose = cameraAt(view.camera, frame);
      const key = JSON.stringify(pose);
      if (checked.has(key)) continue;
      checked.add(key);
      const where = `обводка ${name}, кадр ${frame} (${(frame / fps).toFixed(2)} с от начала плана)`;
      const eye = stage.eye(pose);
      const seen = target.points.map(eye);
      const [xs, ys] = [seen.map((p) => p[0]), seen.map((p) => p[1])];
      const whom = stage.whom(pose, 0, [Math.min(...xs) - 1, Math.min(...ys) - 1, Math.max(...xs) + 1, Math.max(...ys) + 1]);
      const share = hiddenShare(target.points, own, eye, whom, rule.depth_m);
      if (share > rule.hidden)
        throw new Error(`${where}: цель закрыта другими предметами на ${Math.round(share * 100)} % — больше ${Math.round(rule.hidden * 100)} %`);
    }
  }

  return (g, frame) => {
    paint(g, frame);
    const pose = cameraAt(view.camera, frame);
    const k = fade(frame);
    if (summary) drawSchema(g, summary, labels, stage.eye(pose), place, k, area);
    for (const { event, target, rule, seed } of circles) {
      const share = drawn(frame, event);
      if (share > 0) drawCircle(g, ring(pose, target, rule), share, seed);
    }
    if (summary) drawLabels(g, summary, labels, stage.eye(pose), place, k);
    words(g, frame);
    const state = timer ? countdown(frame, timer, fps) : null;
    if (state && stopwatch) drawStopwatch(g, stopwatch, [W, H], state);
    if (caption) writeCaption(g, caption, summary ? { ink: summary.ink, k } : undefined);
  };
}

/**
 * Обводка события: цель и правило карандаша из задания.
 * @param {SceneView} view
 * @param {Event} event
 * @param {number} seed
 */
function aimed(view, event, seed) {
  const name = String(event.value);
  const target = view.targets?.[name];
  const rule = view.circle;
  if (!target || !rule) throw new Error(`обводка ${name}: её цели нет в задании`);
  return { event, name, target, rule, seed };
}

// Картинка загадки — её сцена в объёме (docs/TZ/shorts.md): камера идёт по сцене, комикс рисует её панелью; поверх —
// метки мест картинки (docs/ARCHIVE/TZ-pins.md), красная обводка улики ответа, секундомер таймера и надпись рубрики. В сводке
// панель бледнеет до бумаги, проступает схема с подписями, и карандаш обводит улики ответа; у сводки-разреза
// (docs/ARCHIVE/TZ-sightlines.md) улица уходит совсем, и на бумаге проступает разрез с линиями взгляда. До первого кадра вид
// проходит все кадры плана и отказывает, если надпись, метка, подпись схемы или обводка выходит за кадр или в зону
// Shorts (ФТ-7), подписи наезжают друг на друга или на слова, или цель обводки закрыта другими предметами.
import { layoutCaption, writeCaption } from '../caption.js';
import { drawCircle, drawn, hiddenShare, outside, oval, reach, safe, stray } from '../scenery/circle.js';
import { makeComic } from '../scenery/comic.js';
import { cameraAt } from '../scenery/move.js';
import { drawSection, fitSection, sectionRoom, sightMarks, silhouette } from '../scenery/section.js';
import { show } from '../scenery/stage.js';
import { countdown, drawStopwatch, stopwatchBox } from '../scenery/stopwatch.js';
import {
  drawLabels,
  drawLeaders,
  drawSchema,
  labelBoxes,
  layoutLabels,
  layoutPins,
  leaderDots,
  misplaced,
  paperShare,
  schemaMarks,
} from '../scenery/summary.js';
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
  const summary = view.summary;
  const paper = view.events.find((e) => e.kind === 'paper');
  if (paper && !summary) throw new Error('у плана бумага сводки, а самой сводки в задании нет');
  /** @param {number} frame */
  const fade = (frame) => (paper ? paperShare(frame, paper) : 0);
  const comic = makeComic(view.look, scene.objects);
  const passes = { lit: new Uint8ClampedArray(W * H * 4), ids: new Uint32Array(W * H), normals: new Uint8ClampedArray(W * H * 4) };
  const cut = summary?.section ?? null; // сводка-разрез: с конца бумаги улицы нет — кадр без сцены в объёме
  /** @param {CanvasRenderingContext2D} g @param {number} frame */
  const paint = (g, frame) => {
    const k = fade(frame);
    if (cut && k >= 1) return comic.blank(g);
    stage.passes(cameraAt(view.camera, frame), frame / fps, passes);
    comic.art(g, passes, k);
    if (!cut) return;
    g.save(); // улица уходит под бумагу вместе с тем, как проступает разрез
    g.globalAlpha = k;
    g.fillStyle = view.look.paper;
    g.fillRect(comic.inner[0], comic.inner[1], comic.inner[2] - comic.inner[0], comic.inner[3] - comic.inner[1]);
    g.restore();
  };
  /** @param {CanvasRenderingContext2D} g @param {number} frame */
  const words = (g, frame) => {
    const pose = cameraAt(view.camera, frame);
    comic.words(g, frame, (point) => stage.project(pose, point));
  };
  const place = comic.toPanel; // точка кадра сцены — в точку кадра плана
  const area = comic.inner; // где рисунок плана
  /** @param {number} frame — где на кадре слова, что уже звучат */
  const said = (frame) => {
    const pose = cameraAt(view.camera, frame);
    return comic.boxes(frame, (point) => stage.project(pose, point));
  };

  const circles = [...view.events.filter((e) => e.kind === 'circle'), ...(summary?.circles ?? [])].map((event, i) =>
    aimed(view, event, CIRCLE_SEED + i),
  );
  const labels = summary ? layoutLabels(summary, measurer(TYPED)) : [];
  const room = safe(view.zones, W, H);
  // Разрез — чертёж без перспективы между рубрикой и словами плана, с полем панели от них; его глаз ведёт и подписи
  // сводки, и её обводки: точки сцены на разрезе — там, где их показывает чертёж.
  const fitted = cut
    ? fitSection(cut, sectionRoom(room, area, caption?.box ?? null, said(view.length - 1).map((word) => word.box), view.look.margin_px))
    : null;
  const shapes = new Map(
    (cut?.figures ?? []).map((figure) => {
      const thing = scene.objects.find((one) => one.id === figure.id);
      if (!thing) throw new Error(`разрез: фигурки ${figure.id} нет в сцене`);
      return [figure.id, silhouette(String(thing.svg))];
    }),
  );
  /** @param {Pose} pose — глаз и место на кадре для подписей и обводок сводки */
  const sighted = (pose) =>
    fitted ? { eye: fitted.eye, at: (/** @type {[number, number]} */ point) => point } : { eye: stage.eye(pose), at: place };
  const pinLook = view.pins;
  if (scene.pins?.length && !pinLook) throw new Error('у картинки метки мест, а их вида в задании нет');
  const pins = scene.pins && pinLook ? layoutPins(scene.pins, pinLook, measurer(TYPED)) : [];
  /**
   * Овал цели на кадре плана камерой pose.
   * @param {Pose} pose
   * @param {Target} target
   * @param {CircleLook} rule
   */
  const ring = (pose, target, rule) => {
    const { eye, at } = sighted(pose);
    return oval(target.points.map((point) => at(/** @type {[number, number]} */ (eye(point).slice(0, 2)))), rule);
  };

  const timer = view.events.find((e) => e.kind === 'timer');
  const stopwatch = view.stopwatch;
  if (timer && !stopwatch) throw new Error('у плана таймер, а секундомера в задании нет');

  // Проверка до первого кадра: надписи — вне зон Shorts на каждом кадре, где видны; рубрика и секундомер стоят на месте.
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

  // Метки мест — весь план, подписи схемы — с бумаги до конца: в безопасной части кадра и на панели, не наезжают друг
  // на друга, на надписи, слова, точки выносок и знаки схемы, ни на обводки, начатые к этому кадру.
  const from = pins.length ? 0 : (paper?.start ?? view.length);
  for (let frame = from; frame < view.length; frame++) {
    const pose = cameraAt(view.camera, frame);
    const eye = stage.eye(pose);
    const schema = summary && paper && frame >= paper.start ? summary : null;
    const sight = sighted(pose);
    const when = `, кадр ${frame} (${(frame / fps).toFixed(2)} с от начала плана)`;
    const placed = [...labelBoxes(pins, eye, place, when), ...(schema ? labelBoxes(labels, sight.eye, sight.at, when) : [])];
    const near = [
      ...fixed,
      ...said(frame),
      ...(pinLook ? leaderDots(pins, pinLook.line_px, eye, place) : []),
      ...(schema ? schemaMarks(schema, labels, sight.eye, sight.at) : []),
    ];
    const strokes = schema ? sightMarks(schema, sight.eye) : [];
    const rings = circles.filter(({ event }) => event.start <= frame).map((c) => ({ what: `обводку ${c.name}`, ring: ring(pose, c.target, c.rule) }));
    const wrong = misplaced(placed, near, rings, room, area, [W, H], when, strokes);
    if (wrong) throw new Error(wrong);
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
    if (fitted) continue; // на разрезе цель обводки — его чертёж: впереди сечения ничего нет, закрыть её нечему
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
    if (pinLook) {
      drawLeaders(g, pinLook, pins, stage.eye(pose), place, 1, area);
      drawLabels(g, pinLook, pins, stage.eye(pose), place, 1);
    }
    const sight = sighted(pose);
    if (summary && fitted) {
      drawSection(g, summary, fitted, shapes, k, frame);
      drawLeaders(g, summary, labels, sight.eye, sight.at, k, area);
    } else if (summary) drawSchema(g, summary, labels, sight.eye, sight.at, k, area);
    for (const { event, target, rule, seed } of circles) {
      const share = drawn(frame, event);
      if (share > 0) drawCircle(g, ring(pose, target, rule), share, seed);
    }
    if (summary) drawLabels(g, summary, labels, sight.eye, sight.at, k);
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

// Улики: точная геометрия (shapes.js и items/<имя>.js), нарисованная тушью (pen.js). На бумагу рисунок кладётся
// умножением. План грузит только свои улики, поэтому новая чужих планов не задевает.
import { makeProgram, makeTexture, openGl } from '../gl.js';
import { H, W, makeCanvas } from '../kit.js';
import { PEN } from './pen.js';
import { HEAD, shapesSource } from './shapes.js';

/** @import { Program } from '../gl.js' */
/** @import { Evidence, Item } from '../types.js' */

const ORBIT = 0.1; // на сколько радиан взгляд обходит вещь за всё время
const APPROACH = 0.07; // и какую долю пути до неё проходит
const SURFACE = 0; // место текстуры, на которую ложится геометрия; дальше — печать вещей

/** @typedef {{ view: Evidence, shapes: Program, prints: [string, number][] }} Ready улика: вид, программа и печать на местах текстур */
/** @typedef {{ canvas: HTMLCanvasElement, gl: WebGL2RenderingContext, items: Map<string, Ready>, prints: Map<() => HTMLCanvasElement, number>, pen: Program, target: WebGLFramebuffer }} Studio */
/** @type {Studio | undefined} */
let studio;

/**
 * Подготовить улики: каждую один раз, когда шрифты уже загружены.
 * @param {Iterable<string>} names
 */
export async function loadEvidence(names) {
  for (const name of names) {
    studio ??= makeStudio();
    if (!studio.items.has(name)) {
      const { default: item } = await import(`./items/${name}.js`);
      studio.items.set(name, ready(studio, item));
    }
  }
}

/** Улика, которую уже подготовили. @param {string} name */
function itemOf(name) {
  const item = studio?.items.get(name);
  if (!studio || !item) throw new Error(`улика ${name} не подготовлена`);
  return { studio, item };
}

/** Места на рисунке улики, которые можно обвести и отметить. @param {string} name */
export function spotsOf(name) {
  return itemOf(name).item.view.spots ?? {};
}

/**
 * Рисунок улики во весь кадр: reveal — сколько проступило, turn — насколько взгляд обошёл вещь, rx и ry — края.
 * @param {string} name
 * @param {{ reveal: number, turn: number, rx: number, ry: number, seed: number }} options
 */
export function drawEvidence(name, { reveal, turn, rx, ry, seed }) {
  const { studio: { canvas, gl, pen, target }, item: { view, shapes, prints } } = itemOf(name);
  gl.viewport(0, 0, W, H);

  gl.bindFramebuffer(gl.FRAMEBUFFER, target);
  shapes.use();
  gl.uniform3f(shapes.at('from'), ...eye(view, turn));
  gl.uniform3f(shapes.at('to'), ...view.to);
  gl.uniform1f(shapes.at('lens'), view.lens);
  gl.uniform1f(shapes.at('spot'), view.spot);
  for (const [name, unit] of prints) gl.uniform1i(shapes.at(name), unit);
  gl.drawArrays(gl.TRIANGLES, 0, 3);

  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  pen.use();
  gl.uniform1i(pen.at('shapes'), SURFACE);
  gl.uniform1f(pen.at('reveal'), reveal);
  gl.uniform1f(pen.at('seed'), seed);
  gl.uniform2f(pen.at('area'), rx, ry);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  return canvas;
}

/**
 * Откуда смотрим: взгляд понемногу обходит вещь и приближается.
 * @param {Pick<Evidence, 'from' | 'to'>} view
 * @param {number} turn
 * @returns {[number, number, number]}
 */
export function eye({ from, to }, turn) {
  const angle = ORBIT * (turn - 0.5);
  const [c, s] = [Math.cos(angle), Math.sin(angle)];
  const [dx, dy, dz] = from.map((value, i) => (value - to[i]) * (1 - APPROACH * turn));
  return [to[0] + dx * c + dz * s, to[1] + dy, to[2] + dz * c - dx * s];
}

/**
 * Программа и печать улики. Одна и та же печать у разных улик — одна текстура.
 * @param {Studio} studio
 * @param {Item} item
 * @returns {Ready}
 */
function ready({ gl, prints }, { view, code, prints: own }) {
  /** @type {[string, number][]} */
  const units = Object.entries(own).map(([uniform, print]) => {
    const unit = prints.get(print) ?? SURFACE + 1 + prints.size;
    if (!prints.has(print)) makeTexture(gl, unit, print());
    prints.set(print, unit);
    return [uniform, unit];
  });
  return { view, shapes: makeProgram(gl, shapesSource(code)), prints: units };
}

/** @returns {Studio} */
function makeStudio() {
  const canvas = makeCanvas(W, H);
  const gl = openGl(canvas);
  const pen = makeProgram(gl, HEAD + PEN);
  const surface = makeTexture(gl, SURFACE, null);
  const target = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, target);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, surface, 0);
  return { canvas, gl, items: new Map(), prints: new Map(), pen, target };
}

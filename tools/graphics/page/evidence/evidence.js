// Улики: точная геометрия (shapes.js), нарисованная тушью (pen.js). На бумагу рисунок кладётся умножением.
import { NOISE, makeProgram, makeTexture, openGl } from '../gl.js';
import { H, W, makeCanvas } from '../kit.js';
import { PEN } from './pen.js';
import { banknote, railwayTickets } from './prints.js';
import { SHAPES } from './shapes.js';
import entries from './catalogue.json' with { type: 'json' };

/** @import { Program } from '../gl.js' */
/** @import { Evidence } from '../types.js' */

/** @type {Record<string, Evidence>} */
const CATALOGUE = /** @type {any} */ (entries);
const NAMES = Object.keys(CATALOGUE);
const ORBIT = 0.1; // на сколько радиан взгляд обходит вещь за всё время
const APPROACH = 0.07; // и какую долю пути до неё проходит

const HEAD = `#version 300 es
precision highp float;
out vec4 o;
const vec2 R = vec2(${W}., ${H}.);
${NAMES.map((name, i) => `#define ${macro(name)} ${i}`).join('\n')}
${NOISE}`;

/** @typedef {{ canvas: HTMLCanvasElement, gl: WebGL2RenderingContext, shapes: Map<string, Program>, pen: Program, target: WebGLFramebuffer }} Studio */
/** @type {Studio | undefined} */
let studio;

/** Имя улики в шейдере: glass — ITEM_GLASS. @param {string} name */
export function macro(name) {
  return `ITEM_${name.toUpperCase().replaceAll('-', '_')}`;
}

/**
 * Шейдер геометрии одной улики: её номер — константа.
 * @param {string} name
 */
export function shapesSource(name) {
  const index = NAMES.indexOf(name);
  if (index < 0) throw new Error(`улики ${name} нет в каталоге`);
  return `${HEAD}\nconst int item = ${index};\n${SHAPES}`;
}

/** Места на рисунке улики, которые можно обвести и отметить. @param {string} name */
export function spotsOf(name) {
  return CATALOGUE[name].spots ?? {};
}

/** Подготовить видеокарту: один раз, когда шрифты уже загружены. */
export function loadEvidence() {
  studio ??= makeStudio();
}

/**
 * Рисунок улики во весь кадр: reveal — сколько проступило, turn — насколько взгляд обошёл вещь, rx и ry — края.
 * @param {string} name
 * @param {{ reveal: number, turn: number, rx: number, ry: number, seed: number }} options
 */
export function drawEvidence(name, { reveal, turn, rx, ry, seed }) {
  if (!studio) throw new Error('улики не подготовлены');
  const { canvas, gl, pen, target } = studio;
  const view = CATALOGUE[name];
  const shapes = shapesOf(studio, name);
  gl.viewport(0, 0, W, H);

  gl.bindFramebuffer(gl.FRAMEBUFFER, target);
  shapes.use();
  gl.uniform3f(shapes.at('from'), ...eye(view, turn));
  gl.uniform3f(shapes.at('to'), ...view.to);
  gl.uniform1f(shapes.at('lens'), view.lens);
  gl.uniform1f(shapes.at('spot'), view.spot);
  gl.uniform1i(shapes.at('noteTexture'), 1);
  gl.uniform1i(shapes.at('ticketTexture'), 2);
  gl.drawArrays(gl.TRIANGLES, 0, 3);

  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  pen.use();
  gl.uniform1i(pen.at('shapes'), 0);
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
 * Программа геометрии одной улики: собирается, когда улику рисуют впервые.
 * @param {Studio} studio
 * @param {string} name
 */
function shapesOf(studio, name) {
  let program = studio.shapes.get(name);
  if (!program) {
    program = makeProgram(studio.gl, shapesSource(name));
    studio.shapes.set(name, program);
  }
  return program;
}

/** @returns {Studio} */
function makeStudio() {
  const canvas = makeCanvas(W, H);
  const gl = openGl(canvas);
  const shapes = new Map();
  const pen = makeProgram(gl, HEAD + PEN);
  const surface = makeTexture(gl, 0, null);
  const target = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, target);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, surface, 0);
  makeTexture(gl, 1, banknote());
  makeTexture(gl, 2, railwayTickets());
  return { canvas, gl, shapes, pen, target };
}

// Улики: точная геометрия (shapes.js), нарисованная тушью (pen.js). На бумагу рисунок кладётся умножением.
import { H, W, makeCanvas } from '../kit.js';
import { PEN } from './pen.js';
import { banknote, railwayTickets } from './prints.js';
import { NOISE, SHAPES } from './shapes.js';
import entries from './catalogue.json' with { type: 'json' };

/** @import { Evidence } from '../types.js' */

/** @type {Record<string, Evidence>} */
const CATALOGUE = /** @type {any} */ (entries);
const NAMES = Object.keys(CATALOGUE);
const ORBIT = 0.1; // на сколько радиан взгляд обходит вещь за всё время
const APPROACH = 0.07; // и какую долю пути до неё проходит

const VERTEX = `#version 300 es
void main() {
  vec2 v = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  gl_Position = vec4(v * 2. - 1., 0, 1);
}`;
const HEAD = `#version 300 es
precision highp float;
out vec4 o;
const vec2 R = vec2(${W}., ${H}.);
${NAMES.map((name, i) => `#define ITEM_${name.toUpperCase()} ${i}`).join('\n')}
${NOISE}`;

/** @typedef {{ use: () => void, at: (name: string) => WebGLUniformLocation | null }} Program */
/** @typedef {{ canvas: HTMLCanvasElement, gl: WebGL2RenderingContext, shapes: Program, pen: Program, target: WebGLFramebuffer }} Studio */
/** @type {Studio | undefined} */
let studio;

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
  const { canvas, gl, shapes, pen, target } = studio;
  const view = CATALOGUE[name];
  gl.viewport(0, 0, W, H);

  gl.bindFramebuffer(gl.FRAMEBUFFER, target);
  shapes.use();
  gl.uniform1i(shapes.at('item'), NAMES.indexOf(name));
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

/** @returns {Studio} */
function makeStudio() {
  const canvas = makeCanvas(W, H);
  const gl = canvas.getContext('webgl2', { preserveDrawingBuffer: true, antialias: false });
  if (!gl) throw new Error('Chrome не даёт WebGL');
  const shapes = makeProgram(gl, HEAD + SHAPES);
  const pen = makeProgram(gl, HEAD + PEN);
  const surface = makeTexture(gl, 0, null);
  const target = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, target);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, surface, 0);
  makeTexture(gl, 1, banknote());
  makeTexture(gl, 2, railwayTickets());
  return { canvas, gl, shapes, pen, target };
}

/**
 * @param {WebGL2RenderingContext} gl
 * @param {string} fragment
 * @returns {Program}
 */
function makeProgram(gl, fragment) {
  const program = gl.createProgram();
  for (const [type, source] of /** @type {const} */ ([[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, fragment]])) {
    const shader = gl.createShader(type);
    if (!shader) throw new Error('видеокарта не приняла шейдер');
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) ?? 'шейдер');
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) ?? 'шейдер');
  return { use: () => gl.useProgram(program), at: (name) => gl.getUniformLocation(program, name) };
}

/**
 * Текстура на своём месте unit: картинка или, без неё, пустой кадр.
 * @param {WebGL2RenderingContext} gl
 * @param {number} unit
 * @param {HTMLCanvasElement | null} image
 */
function makeTexture(gl, unit, image) {
  const texture = gl.createTexture();
  gl.activeTexture(gl.TEXTURE0 + unit);
  gl.bindTexture(gl.TEXTURE_2D, texture);
  if (image) {
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
  } else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, image ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  return texture;
}

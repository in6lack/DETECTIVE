// Иллюстрация из задания: рисунок генератора, на котором лица затушёваны углём.
import { NOISE, makeProgram, makeTexture, openGl } from './gl.js';
import { loadImage, makeCanvas } from './kit.js';
import limits from './limits.json' with { type: 'json' };

/** @import { Face } from './types.js' */
/** @import { Program } from './gl.js' */

export const MOST_FACES = limits.faces; // столько лиц затушуем на одной картинке
// Шаг смаза в долях полуоси овала: зрачки и губы расходятся, тени глазниц и носа остаются при любом размере лица.
const SPREAD = 0.03;
// Овал затушёван целиком, за краем уголь сходит на нет: от этой доли полуоси до этой.
export const EDGE = [0.95, 1.25];
// Светлое под овалом — бумага за профилем и блики кожи — не темнеет до серого тона угля, а растирается в дымку:
// от этой светлоты дымки до этой уголь уступает ей. Иначе перед лицом в профиль висит серое пятно (владелец,
// 13.12.2026). Бумага рисунков — 0.80–0.90, кожа в тени и черты — ниже 0.70 (замер по 115 лицам первой серии).
const PAPER = [0.7, 0.82];
// Шаг дымки — во столько раз шире шага смаза: контур профиля на бумаге и черты светлого лица расплываются целиком.
const HAZE = 3;

// Внутри каждого овала картинка смазывается вдоль штриха и темнеет от полей шляпы: остаются тени глазниц, носа и скулы,
// черт нет; светлое — бумага и блики — расплывается дымкой без угля. Размеры — в точках картинки, поэтому уголь везде
// одинаков.
const SMUDGE = `#version 300 es
precision highp float;
out vec4 o;
uniform sampler2D picture;
uniform vec2 size;
uniform int count;
uniform vec4 face[${MOST_FACES}]; // середина и полуоси
uniform float strength[${MOST_FACES}];
${NOISE}
void main() {
  vec2 px = vec2(gl_FragCoord.x, size.y - gl_FragCoord.y);
  vec3 c = texture(picture, px / size).rgb;
  for (int k = 0; k < count; k++) {
    vec2 q = (px - face[k].xy) / face[k].zw;
    float wobble = (fbm(px * .02) - .5) * .30; // край неровный
    float inside = 1. - smoothstep(${EDGE[0]}, ${EDGE[1]}, length(q) + wobble);
    if (inside <= 0.) continue;

    // смазать
    float wide = face[k].z, sum = 0., light = 0.;
    vec3 soft = vec3(0), haze = vec3(0);
    vec2 shake = (vec2(vn(px * .10), vn(px * .10 + 31.)) - .5) * wide * .07;
    for (int x = -5; x <= 5; x++) for (int y = -5; y <= 5; y++) {
      float g = exp(-float(x * x + y * y) / 9.);
      vec3 t = texture(picture, (px + shake + vec2(x, y) * wide * ${SPREAD}) / size).rgb;
      soft += g * t;
      light += g * dot(t, vec3(.333));
      haze += g * texture(picture, (px + shake + vec2(x, y) * wide * ${SPREAD * HAZE}) / size).rgb;
      sum += g;
    }
    light /= sum;
    soft /= sum;
    haze /= sum;
    float paper = smoothstep(${PAPER[0]}, ${PAPER[1]}, dot(haze, vec3(.333)));
    vec3 hue = mix(vec3(1.07, 1., .86), soft / max(dot(soft, vec3(.333)), .05), .4);

    // растереть углём: зерно по штриху, тень от полей, четыре тона вместо черт
    vec2 d = rot(-.95) * px;
    float coal = vn(d * vec2(.55, .06)) * .5 + vn(px * .9) * .3 + hash(floor(px / 1.5)) * .2;
    float brim = mix(.30, 0., smoothstep(-.95, .15, q.y));
    light += (coal - .5) * .16 - brim * .55;
    float tone = mix(.05, .26, smoothstep(.17, .25, light));
    tone = mix(tone, .47, smoothstep(.32, .44, light));
    tone = mix(tone, .66, smoothstep(.52, .64, light));
    tone = mix(tone, light * .95, .25) * (.90 + .20 * coal);
    vec3 coalTone = hue * tone + vec3(.012, .008, .004);
    c = mix(c, mix(coalTone, haze, paper), inside * strength[k]);
  }
  o = vec4(c, 1.);
}`;

/** @type {{ canvas: HTMLCanvasElement, gl: WebGL2RenderingContext, program: Program } | undefined} */
let studio;

/**
 * @param {string} file путь от корня проекта
 * @param {Face[]} faces
 * @returns {Promise<HTMLImageElement | HTMLCanvasElement>}
 */
export async function loadDrawing(file, faces) {
  const image = await loadImage(`/${file}`);
  return faces.length ? smudge(image, faces) : image;
}

/**
 * Овалы лиц в точках картинки: середина и полуоси подряд.
 * @param {Pick<Face, 'at' | 'size'>[]} faces
 * @param {number} width
 * @param {number} height
 */
export function ovals(faces, width, height) {
  if (faces.length > MOST_FACES) throw new Error(`лиц на картинке ${faces.length}, а затушевать можно ${MOST_FACES}`);
  return faces.flatMap(({ at, size }) => [at[0] * width, at[1] * height, size[0] * width, size[1] * height]);
}

/** @type {(image: HTMLImageElement, faces: Face[]) => HTMLCanvasElement} */
function smudge(image, faces) {
  studio ??= makeStudio();
  const { canvas, gl, program } = studio;
  const { width, height } = image;
  canvas.width = width;
  canvas.height = height;
  gl.viewport(0, 0, width, height);
  const texture = makeTexture(gl, 0, image);
  program.use();
  gl.uniform1i(program.at('picture'), 0);
  gl.uniform2f(program.at('size'), width, height);
  gl.uniform1i(program.at('count'), faces.length);
  gl.uniform4fv(program.at('face'), ovals(faces, width, height));
  gl.uniform1fv(program.at('strength'), faces.map((face) => face.strength));
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  gl.deleteTexture(texture);
  return makeCanvas(width, height, (g) => g.drawImage(canvas, 0, 0));
}

function makeStudio() {
  const canvas = makeCanvas(1, 1);
  const gl = openGl(canvas);
  return { canvas, gl, program: makeProgram(gl, SMUDGE) };
}

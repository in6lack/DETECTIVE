// Улики как трёхмерная геометрия: шейдер пускает луч в каждую точку кадра и пишет свет, грани и глубину — по ним
// потом рисует перо (pen.js). Единица длины — дециметр.
//
// Здесь общее у всех улик. Сама улика — файл items/<имя>.js: её код даёт thing() — расстояние до её вещей и номер
// материала — и surface() — насколько светла поверхность (x), как блестит (y) и как остёр блик (z). Фигуру, нужную
// одной улике, держат в её файле, нужную нескольким — в things/: правка этого файла перерисовывает все улики.
import { NOISE } from '../gl.js';
import { H, W } from '../kit.js';

export const HEAD = `#version 300 es
precision highp float;
out vec4 o;
const vec2 R = vec2(${W}., ${H}.);
${NOISE}`;

// Материалы, которые знает каждая улика: пол или стол под вещью и стекло. Свои улика нумерует с 2.
const TOOLS = `
uniform vec3 from, to;
uniform float lens, spot;

const float FLOOR = 0., GLASS = 1.;

float box(vec3 p, vec3 b, float r) {
  vec3 q = abs(p) - b + r;
  return length(max(q, 0.)) + min(max(q.x, max(q.y, q.z)), 0.) - r;
}
float capsule(vec3 p, vec3 a, vec3 b, float r) {
  vec3 pa = p - a, ba = b - a;
  return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0., 1.)) - r;
}
vec2 nearest(vec2 a, vec2 b) { return a.x < b.x ? a : b; }
float tri(float x) { return abs(fract(x) - .5) * 2.; }
`;

const EYE = `
// Расстояние до ближайшей вещи и её материал.
vec2 scene(vec3 p) { return nearest(vec2(p.y, FLOOR), thing(p)); }

vec3 normalAt(vec3 p) {
  vec2 e = vec2(.0015, 0);
  return normalize(vec3(scene(p + e.xyy).x - scene(p - e.xyy).x, scene(p + e.yxy).x - scene(p - e.yxy).x,
                        scene(p + e.yyx).x - scene(p - e.yyx).x));
}
float shadowAt(vec3 p, vec3 l, float far) {
  float t = .03, k = 1.;
  for (int i = 0; i < 70; i++) {
    float h = scene(p + l * t).x;
    k = min(k, 26. * h / t);
    t += clamp(h, .012, .25);
    if (k < .005 || t > far) break;
  }
  return clamp(k, 0., 1.);
}

void main() {
  vec2 s = (gl_FragCoord.xy - R * .5) / R.y;
  vec3 f = normalize(to - from), r = normalize(cross(f, vec3(0, 1, 0))), u = cross(r, f);
  vec3 ray = normalize(f * lens + r * s.x + u * s.y);
  float t = .5;
  vec2 m = vec2(0);
  bool hit = false;
  for (int i = 0; i < 220; i++) {
    m = scene(from + ray * t);
    if (m.x < .0008 * t) { hit = true; break; }
    t += m.x * .9;
    if (t > 40.) break;
  }
  if (!hit) { o = vec4(0, 0, 0, 1); return; }
  int material = int(m.y + .5);
  vec3 p = from + ray * t, n = normalAt(p), l = to + vec3(-3.4, 4.6, 2.4) - p;
  float far = length(l);
  l /= far;
  vec3 look = surface(material, p, n);
  float lit = shadowAt(p + n * .01, l, far), facing = max(dot(n, l), 0.), open = 1.;
  for (int i = 1; i < 5; i++) { float h = .07 * float(i); open -= (h - scene(p + n * h).x) * .9 / float(i); }
  open = clamp(open, 0., 1.);
  float gleam = pow(max(dot(n, normalize(l - ray)), 0.), look.z) * look.y * lit;
  if (material == int(GLASS)) {
    gleam += pow(1. - max(dot(n, -ray), 0.), 2.5) * .55;
    gleam += .5 * smoothstep(.55, .9, vn(reflect(ray, n).xy * 4. + 2.));
  }
  float pool = exp(-pow(length((p.xz - to.xz) / vec2(1.25, 1.)) / spot, 2.6)); // круг света
  float tone = (look.x * (.07 + .14 * open + 1.05 * facing * lit) + gleam) * mix(.02, 1., pool);
  float edges = fract(m.y * .137 + .1) * .5 + .25 * dot(n, normalize(vec3(.35, .8, .5))) + .25;
  o = vec4(pow(clamp(tone, 0., 1.), .5), edges, clamp(t / 14., 0., 1.), 1.);
}`;

/** Шейдер геометрии улики по её коду. @param {string} code */
export function shapesSource(code) {
  return HEAD + TOOLS + code + EYE;
}

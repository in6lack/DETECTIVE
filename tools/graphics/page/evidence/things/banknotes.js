// Пачка банкнот: геометрия, краска и печать.
import { DISPLAY, HAND, TYPED, makeCanvas } from '../../kit.js';

const BLACK = '#111';

export const BANKNOTES = `
uniform sampler2D noteTexture;
const float NOTES = 3., STRING = 4.;

// Пачка банкнот, перевязанная шпагатом с бантом.
vec2 money(vec3 p) {
  float layer = floor(p.y * 34.);
  vec3 q = p;
  q.x += .022 * (hash(vec2(layer, 1.)) - .5);
  q.z += .022 * (hash(vec2(layer, 5.)) - .5);
  vec2 d = vec2(box(q - vec3(0, .24, 0), vec3(1.06, .24, .66), .012) * .8, NOTES);
  float shell = abs(box(p - vec3(0, .24, 0), vec3(1.075, .255, .675), .05)) - .02;
  float s = min(max(shell, abs(p.x + .06) - .03), max(shell, abs(p.z - .02) - .03));
  vec3 b = p - vec3(-.06, .53, .02), l = b;
  l.xz *= rot(.5);
  l.x = abs(l.x) - .17;
  l.xy *= rot(-.35);
  float loop = length(vec2(length(l.xz * vec2(1., 1.7)) - .15, l.y)) - .026;
  s = min(min(s, loop * .6), length(b) - .055);
  s = min(s, capsule(b, vec3(0), vec3(.30, -.05, .34), .024));
  s = min(s, capsule(b, vec3(0), vec3(-.12, -.05, .42), .024));
  return nearest(d, vec2(s, STRING));
}
vec3 notePaint(vec3 q, vec3 n) {
  float print = n.y > .8 ? texture(noteTexture, q.xz / vec2(2.12, 1.32) + .5).r : .62 + .38 * step(.45, fract(q.y * 34.));
  return vec3(.92 * print, 0., 30.);
}
vec3 stringPaint(vec3 p) { return vec3(.42 + .2 * sin(dot(p, vec3(60., 40., 55.))), 0., 30.); }`;

/** Белая пятифунтовая: чёрная печать с одной стороны. */
export function banknote() {
  return makeCanvas(1024, 640, (g) => {
    g.fillStyle = '#fff';
    g.fillRect(0, 0, 1024, 640);
    g.fillStyle = g.strokeStyle = BLACK;
    g.font = `74px "${TYPED}"`;
    g.fillText('Five Pounds', 300, 250);
    g.font = `96px "${DISPLAY}"`;
    g.fillText('£5', 70, 140);
    g.fillText('£5', 840, 590);
    g.font = `34px "${HAND}"`;
    g.fillText('I promise to pay the bearer on demand', 190, 350);
    g.fillText('the sum of five pounds', 330, 410);
    g.font = `600 120px "${DISPLAY}"`;
    g.fillText('Five', 70, 580);
    g.lineWidth = 5;
    g.strokeRect(26, 26, 972, 588);
    g.lineWidth = 2;
    g.strokeRect(38, 38, 948, 564);
  });
}

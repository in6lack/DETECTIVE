// Перо: превращает снимок геометрии в рисунок тушью — контур, размывка в три тона, сухая кисть и рваный край.

export const PEN = `
uniform sampler2D shapes; // свет, грани и глубина
uniform float reveal, seed;
uniform vec2 area; // полуоси рисунка в точках кадра

vec4 at(vec2 px) { return texture(shapes, px / R); }

void main() {
  vec2 px = gl_FragCoord.xy;
  // рука дрожит: рисунок слегка плывёт
  vec2 w = px + (vec2(fbm(px * .012 + seed), fbm(px * .012 + seed + 40.)) - .5) * 7.;
  w += (vec2(vn(px * .06), vn(px * .06 + 9.)) - .5) * 1.6;

  // контур — там, где рвутся грани или глубина
  vec4 c = at(w);
  float edge = 0., width = 1.1 + 1.5 * vn(px * .011 + seed);
  for (int i = 0; i < 8; i++) {
    float a = float(i) * .7854;
    vec4 q = at(w + vec2(cos(a), sin(a)) * width);
    edge = max(edge, max(abs(q.g - c.g) * 2.6, abs(q.b - c.b) * 26.));
  }
  float line = smoothstep(.22, .62, edge) * (.55 + .45 * vn(px * .09 + seed));

  // размывка в три тона с грязными краями
  float tone = c.r, blot = fbm(px * .0075 + seed * 3.), fine = fbm(px * .05), grain = hash(px) - .5;
  float level = tone + (blot - .5) * .26 + (fine - .5) * .20;
  float wash = mix(.0, .20, smoothstep(.20, .27, level));
  wash = mix(wash, .52, smoothstep(.40, .48, level));
  wash = mix(wash, 1., smoothstep(.60, .70, level));
  wash *= 1. + .16 * (fine - .5);

  // сухая кисть: вертикальные полосы в полутенях
  vec2 d = rot(.10 + .12 * sin(px.x * .002 + seed)) * px;
  float streak = vn(vec2(d.x * .20, d.y * .006 + seed)) * .6 + vn(vec2(d.x * .55, d.y * .012)) * .4;
  float dry = smoothstep(.52, .70, streak) * smoothstep(.62, .12, tone);
  wash = mix(wash, wash * .35 + .05, smoothstep(.60, .38, streak) * smoothstep(.75, .30, tone) * .6);
  wash = mix(wash, max(wash, .30), dry * .5);
  float ink = 1. - min(wash, 1.) * (1. - line * .93);

  // край рисунка: мазки кисти, обрывающиеся на бумаге
  vec2 from = px - R * .5, q = from / area, b = rot(-.20) * from;
  float lane = floor(b.y / 64. + .35 * vn(vec2(b.x * .003, seed))), luck = hash(vec2(lane, seed + 3.));
  float jitter = (luck - .5) * .40 + (vn(vec2(b.y * .22, lane)) - .5) * .07 + (fbm(px * .02) - .5) * .10;
  float away = pow(pow(abs(q.x), 2.6) + pow(abs(q.y), 2.6), 1. / 2.6) + jitter;
  float bristle = vn(vec2(b.y * .26, b.x * .009 + lane)) * .75 + vn(vec2(b.y * .7, b.x * .02)) * .25;
  float mask = 1. - smoothstep(.90, 1.0 + .16 * bristle, away);
  mask *= mix(1., smoothstep(.30, .62, bristle), smoothstep(.80, 1.02, away));

  // рисунок проступает мазками наискось
  float sweep = dot(from, normalize(vec2(.86, -.5))) / length(area) * .5 + .5 + (luck - .5) * .30 + (bristle - .5) * .08;
  mask *= smoothstep(0., .05, reveal * 1.45 - .15 - sweep);

  ink *= mask;
  ink = clamp(ink + grain * .10 * ink, 0., 1.);
  o = vec4(mix(vec3(1.), vec3(.065, .058, .052), ink), 1.);
}`;

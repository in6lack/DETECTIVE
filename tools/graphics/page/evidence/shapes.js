// Улики как трёхмерная геометрия: шейдер пускает луч в каждую точку кадра и пишет свет, грани и глубину — по ним
// потом рисует перо (pen.js). Единица длины — дециметр.

export const NOISE = `
float hash(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * .1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}
float vn(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) {
  float a = .5, s = 0.;
  for (int i = 0; i < 5; i++) { s += a * vn(p); p = mat2(1.6, 1.2, -1.2, 1.6) * p + 7.3; a *= .5; }
  return s;
}
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
`;

// Номер улики приходит именем: ITEM_GLASS и так далее — по каталогу.
export const SHAPES = `
uniform int item;
uniform vec3 from, to;
uniform float lens, spot;
uniform sampler2D noteTexture, ticketTexture;

const float FLOOR = 0., GLASS = 1., WAX = 2., NOTES = 3., STRING = 4., WOOD = 5., VELVET = 6., PEARL = 7., CARD = 8.;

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

// Где на столе стоит каждая вещь.
vec3 onTableMoney(vec3 p) { p -= vec3(-2.5, 0, -.55); p.xz *= rot(-.3); return p; }
vec3 onTableBox(vec3 p) { p -= vec3(2.35, 0, -.75); p.xz *= rot(.28); return p; }
vec3 onTableTickets(vec3 p) { return p - vec3(1.45, 0, 1.15); }

// Осколок: треугольная пластинка.
float shard(vec3 p, vec2 at, float turn, float size, float tilt) {
  p.xz -= at;
  p.xz *= rot(turn);
  p.xy *= rot(tilt);
  p.y -= .018 + abs(tilt) * size * .5;
  p.y -= p.x * p.x * .35 * .25;
  vec2 q = p.xz / size;
  float d = max(max(dot(q, normalize(vec2(1., .35))), dot(q, normalize(vec2(-.55, 1.)))), dot(q, normalize(vec2(-.5, -1.)))) - .42;
  return max(d * size, abs(p.y) - .012) * .8;
}
float shards(vec3 p) {
  float d = shard(p, vec2(1.05, .55), .4, .62, .05);
  d = min(d, shard(p, vec2(.35, .95), 2.1, .50, -.06));
  d = min(d, shard(p, vec2(1.65, -.35), 4.0, .44, .10));
  d = min(d, shard(p, vec2(-.55, 1.15), 1.2, .40, .04));
  d = min(d, shard(p, vec2(.95, -.85), 5.2, .50, .22));
  d = min(d, shard(p, vec2(1.75, .95), 3.1, .26, .0));
  d = min(d, shard(p, vec2(-1.45, .75), .2, .34, -.1));
  d = min(d, shard(p, vec2(.15, 1.6), 3.9, .28, .02));
  return min(d, shard(p, vec2(-1.75, -.45), 2.7, .38, .12));
}
// Дно бутылки с рваным краем.
float stump(vec3 p) {
  p.xz -= vec2(-.55, -.35);
  float th = atan(p.z, p.x) / 6.2832;
  float jag = .62 + .42 * tri(th * 3. + .13) + .2 * tri(th * 7. + .4) + .07 * tri(th * 17.);
  float r = length(p.xz);
  float wall = max(abs(r - .46) - .022, max(p.y - jag, -p.y));
  float base = max(r - .46, abs(p.y - .05) - .05);
  return min(wall, base) * .7;
}
// Отбитое горлышко под целым сургучом с оттиском.
vec2 neck(vec3 p) {
  p.y -= .50;
  p.xy *= rot(-.21);
  float th = atan(p.z, p.y) / 6.2832, r = length(p.yz);
  float profile = .155 + .46 * smoothstep(-.05, -1.05, p.x) + .035 * smoothstep(.045, .0, abs(p.x - .86) - .03);
  float jag = -1.12 + .34 * tri(th * 4. + .2) + .16 * tri(th * 9.) + .06 * tri(th * 23.);
  float glass = max(abs(r - profile) - .02, max(jag - p.x, p.x - 1.12)) * .62;
  float drip = .80 - .34 * vn(vec2(th * 9., 3.)) - .10 * smoothstep(.6, 1., vn(vec2(th * 14., 9.)));
  float bump = .012 * vn(vec2(th * 22., p.x * 9.));
  float crust = .198 + bump + .022 * smoothstep(.06, .0, abs(p.x - .97)) - .02 * smoothstep(1.02, 1.2, p.x);
  vec2 e = vec2(r - crust, abs(p.x - (1.2 + drip) * .5) - (1.2 - drip) * .5) + .05;
  float wax = length(max(e, 0.)) + min(max(e.x, e.y), 0.) - .05;
  wax -= .030 * smoothstep(.02, .0, abs(r - .13) - .014) * step(1.12, p.x);
  wax -= .022 * smoothstep(.02, .0, min(abs(p.y), abs(p.z)) - .012) * step(r, .09) * step(1.12, p.x);
  return nearest(vec2(glass, GLASS), vec2(wax * .8, WAX));
}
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
// Открытая шкатулка с ниткой жемчуга на бархате.
vec2 casket(vec3 p) {
  float outer = box(p - vec3(0, .42, 0), vec3(1.2, .42, .82), .05);
  float inner = box(p - vec3(0, .72, 0), vec3(1.1, .5, .72), .04);
  vec2 d = vec2(max(outer, -inner), WOOD);
  vec3 l = p - vec3(0, .84, -.82);
  l.yz *= rot(1.85);
  float lid = box(l - vec3(0, .12, .82), vec3(1.2, .12, .82), .05);
  float hollow = box(l - vec3(0, .0, .82), vec3(1.1, .14, .72), .03);
  d = nearest(d, vec2(max(lid, -hollow), WOOD));
  float pad = box(p - vec3(0, .52, 0), vec3(1.08, .10, .70), .06) + .015 * sin(p.x * 9.) * sin(p.z * 11.);
  d = nearest(d, vec2(pad * .9, VELVET));
  d = nearest(d, vec2(box(l - vec3(0, .135, .82), vec3(1.06, .02, .68), .02), VELVET));
  const float COUNT = 40.;
  float a = atan(p.z / .42, p.x / .82), i = floor(a / 6.2832 * COUNT + .5) / COUNT * 6.2832;
  float i2 = i + 6.2832 / COUNT * sign(a - i + 1e-5);
  vec3 c = vec3(.82 * cos(i), .68, .42 * sin(i) + .02), c2 = vec3(.82 * cos(i2), .68, .42 * sin(i2) + .02);
  float pearl = length(p - c) - (.052 + .026 * smoothstep(-.6, 1., sin(i)));
  pearl = min(pearl, length(p - c2) - (.052 + .026 * smoothstep(-.6, 1., sin(i2))));
  d = nearest(d, vec2(pearl * .7, PEARL));
  vec3 g = p - vec3(0, .70, .60);
  return nearest(d, vec2((abs(g.x) + abs(g.y) * 1.1 + abs(g.z) - .16) * .58, PEARL));
}
// Два билета внахлёст; где лежит каждый, знает и краска (surface).
vec3 underTicket(vec3 p) { p.xz *= rot(.18); return p; }
vec3 overTicket(vec3 p) { p -= vec3(.34, .065, .26); p.xz *= rot(-.32); return p; }
vec2 tickets(vec3 p) {
  vec2 d = vec2(box(underTicket(p) - vec3(0, .022, 0), vec3(.60, .018, .32), .012), CARD);
  return nearest(d, vec2(box(overTicket(p), vec3(.60, .018, .32), .012), CARD));
}

// Расстояние до ближайшей вещи и её материал.
vec2 scene(vec3 p) {
  vec2 d = vec2(p.y, FLOOR);
  if (item == ITEM_GLASS) return nearest(d, nearest(vec2(shards(p), GLASS), vec2(stump(p), GLASS)));
  if (item == ITEM_NECK) {
    float s = shard(p, vec2(-1.1, .95), 1.2, .4, .05);
    s = min(s, shard(p, vec2(-1.75, .2), 3.2, .5, -.1));
    s = min(s, shard(p, vec2(.2, 1.15), .3, .28, .0));
    return nearest(d, nearest(neck(p), vec2(s, GLASS)));
  }
  if (item == ITEM_MONEY) return nearest(d, money(p));
  if (item == ITEM_BOX) return nearest(d, casket(p));
  if (item == ITEM_TICKETS) return nearest(d, tickets(p));
  // Стол целиком: вдали от вещи хватает её короба, иначе луч считал бы каждую бусину.
  vec3 a = onTableMoney(p), b = onTableBox(p);
  float far = box(a - vec3(0, .3, 0), vec3(1.3, .5, 1.), 0.);
  d = nearest(d, far < .4 ? money(a) : vec2(far, NOTES));
  far = box(b - vec3(0, 1.2, -.5), vec3(1.4, 1.4, 1.5), 0.);
  d = nearest(d, far < .4 ? casket(b) : vec2(far, WOOD));
  return nearest(d, tickets(onTableTickets(p)));
}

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

// Насколько светла поверхность (x), как блестит (y) и как остёр блик (z).
vec3 surface(int material, vec3 p, vec3 n) {
  bool onTable = item == ITEM_TABLE;
  if (material == int(FLOOR)) {
    float tone, shine = 0.;
    if (item == ITEM_GLASS || item == ITEM_NECK) { // доски пола
      float plank = p.x / 1.35 + .21, gap = abs(fract(plank) - .5);
      tone = .70 + .16 * (hash(vec2(floor(plank), 2.)) - .5);
      tone += .12 * (fbm(vec2(p.x * 14., p.z * .9 + floor(plank) * 7.)) - .5);
      tone *= mix(.12, 1., smoothstep(.5, .478, gap));
    } else tone = .34 + .10 * fbm(vec2(p.x * .8, p.z * 9.)); // стол
    if (item == ITEM_GLASS) { // лужа
      float wet = smoothstep(.16, .20, fbm(p.xz * 1.3 + 3.) - length(p.xz - vec2(.35, .1)) * .30 + .12);
      tone *= mix(1., .28, wet);
      shine = wet * .8;
    }
    if (onTable) tone = .40 + .16 * fbm(p.xz * 3.);
    return vec3(tone, shine, 60.);
  }
  if (material == int(GLASS)) return vec3(item == ITEM_NECK ? .30 : .10, 1.6, 70.);
  if (material == int(WAX)) return vec3(.13, .75, 40.);
  if (material == int(NOTES)) {
    vec3 q = onTable ? onTableMoney(p) : p;
    float print = n.y > .8 ? texture(noteTexture, q.xz / vec2(2.12, 1.32) + .5).r : .62 + .38 * step(.45, fract(q.y * 34.));
    return vec3(.92 * print, 0., 30.);
  }
  if (material == int(STRING)) return vec3(.42 + .2 * sin(dot(p, vec3(60., 40., 55.))), 0., 30.);
  if (material == int(WOOD)) return vec3(.26 + .10 * fbm(vec2(p.x * 1.5, p.y * 14. + p.z * 14.)), .5, 30.);
  if (material == int(VELVET)) return vec3(.09, 0., 30.);
  if (material == int(PEARL)) return vec3(.95, 1.5, 50.);
  vec3 c = onTable ? onTableTickets(p) : p;
  bool over = c.y > .045;
  vec2 q = over ? overTicket(c).xz : underTicket(c).xz;
  vec2 uv = (q / vec2(1.20, .64) + .5) * vec2(1., .5) + vec2(0., over ? .5 : 0.);
  return vec3(.9 * (n.y > .8 ? texture(ticketTexture, uv).r : 1.), 0., 30.);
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

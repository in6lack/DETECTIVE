// Открытая шкатулка с жемчугом: геометрия и краска.

export const CASKET = `
const float WOOD = 5., VELVET = 6., PEARL = 7.;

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
vec3 casketPaint(int material, vec3 p) {
  if (material == int(WOOD)) return vec3(.26 + .10 * fbm(vec2(p.x * 1.5, p.y * 14. + p.z * 14.)), .5, 30.);
  if (material == int(VELVET)) return vec3(.09, 0., 30.);
  return vec3(.95, 1.5, 50.); // жемчуг
}`;

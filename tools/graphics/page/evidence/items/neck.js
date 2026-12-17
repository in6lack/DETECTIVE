// Отбитое горлышко под целым сургучом и осколки вокруг.
import { SHARD } from '../things/shards.js';
import view from './neck.json' with { type: 'json' };

const CODE = `${SHARD}
const float WAX = 2.;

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
vec2 thing(vec3 p) {
  float s = shard(p, vec2(-1.1, .95), 1.2, .4, .05);
  s = min(s, shard(p, vec2(-1.75, .2), 3.2, .5, -.1));
  s = min(s, shard(p, vec2(.2, 1.15), .3, .28, .0));
  return nearest(neck(p), vec2(s, GLASS));
}

vec3 surface(int material, vec3 p, vec3 n) {
  if (material == int(GLASS)) return broken(.30);
  if (material == int(WAX)) return vec3(.13, .75, 40.);
  return vec3(planks(p), 0., 60.);
}`;

export default { view, code: CODE, prints: {} };

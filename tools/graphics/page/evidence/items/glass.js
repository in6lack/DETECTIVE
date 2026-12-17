// Разбитая бутылка: осколки, дно и лужа на досках.
import { SHARD } from '../things/shards.js';
import view from './glass.json' with { type: 'json' };

const CODE = `${SHARD}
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
vec2 thing(vec3 p) { return nearest(vec2(shards(p), GLASS), vec2(stump(p), GLASS)); }

vec3 surface(int material, vec3 p, vec3 n) {
  if (material == int(GLASS)) return broken(.10);
  float wet = smoothstep(.16, .20, fbm(p.xz * 1.3 + 3.) - length(p.xz - vec2(.35, .1)) * .30 + .12); // лужа
  return vec3(planks(p) * mix(1., .28, wet), wet * .8, 60.);
}`;

export default { view, code: CODE, prints: {} };

// Битое стекло на досках пола: осколок, доски и блеск стекла. Общее у осколков и горлышка.

export const SHARD = `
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
float planks(vec3 p) {
  float plank = p.x / 1.35 + .21, gap = abs(fract(plank) - .5);
  float tone = .70 + .16 * (hash(vec2(floor(plank), 2.)) - .5);
  tone += .12 * (fbm(vec2(p.x * 14., p.z * .9 + floor(plank) * 7.)) - .5);
  return tone * mix(.12, 1., smoothstep(.5, .478, gap));
}
vec3 broken(float tone) { return vec3(tone, 1.6, 70.); }`;

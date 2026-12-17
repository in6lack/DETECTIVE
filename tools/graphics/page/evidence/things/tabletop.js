// Стол под одной вещью.

export const TABLETOP = `
vec3 tabletop(vec3 p) { return vec3(.34 + .10 * fbm(vec2(p.x * .8, p.z * 9.)), 0., 60.); }`;

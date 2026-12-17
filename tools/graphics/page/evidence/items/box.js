// Открытая шкатулка на столе.
import { CASKET } from '../things/casket.js';
import { TABLETOP } from '../things/tabletop.js';
import view from './box.json' with { type: 'json' };

const CODE = `${CASKET}${TABLETOP}
vec2 thing(vec3 p) { return casket(p); }

vec3 surface(int material, vec3 p, vec3 n) {
  if (material == int(FLOOR)) return tabletop(p);
  return casketPaint(material, p);
}`;

export default { view, code: CODE, prints: {} };

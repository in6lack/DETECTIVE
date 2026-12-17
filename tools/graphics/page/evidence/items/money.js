// Пачка денег на столе.
import { BANKNOTES, banknote } from '../things/banknotes.js';
import { TABLETOP } from '../things/tabletop.js';
import view from './money.json' with { type: 'json' };

const CODE = `${BANKNOTES}${TABLETOP}
vec2 thing(vec3 p) { return money(p); }

vec3 surface(int material, vec3 p, vec3 n) {
  if (material == int(FLOOR)) return tabletop(p);
  if (material == int(NOTES)) return notePaint(p, n);
  return stringPaint(p);
}`;

export default { view, code: CODE, prints: { noteTexture: banknote } };

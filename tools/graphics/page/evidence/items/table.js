// Стол целиком: деньги, шкатулка и билеты.
import { BANKNOTES, banknote } from '../things/banknotes.js';
import { CASKET } from '../things/casket.js';
import { TICKETS, railwayTickets } from '../things/tickets.js';
import view from './table.json' with { type: 'json' };

const CODE = `${BANKNOTES}${CASKET}${TICKETS}
// Где на столе стоит каждая вещь.
vec3 onTableMoney(vec3 p) { p -= vec3(-2.5, 0, -.55); p.xz *= rot(-.3); return p; }
vec3 onTableBox(vec3 p) { p -= vec3(2.35, 0, -.75); p.xz *= rot(.28); return p; }
vec3 onTableTickets(vec3 p) { return p - vec3(1.45, 0, 1.15); }

// Вдали от вещи хватает её короба, иначе луч считал бы каждую бусину.
vec2 thing(vec3 p) {
  vec3 a = onTableMoney(p), b = onTableBox(p);
  float far = box(a - vec3(0, .3, 0), vec3(1.3, .5, 1.), 0.);
  vec2 d = far < .4 ? money(a) : vec2(far, NOTES);
  far = box(b - vec3(0, 1.2, -.5), vec3(1.4, 1.4, 1.5), 0.);
  d = nearest(d, far < .4 ? casket(b) : vec2(far, WOOD));
  return nearest(d, tickets(onTableTickets(p)));
}

vec3 surface(int material, vec3 p, vec3 n) {
  if (material == int(FLOOR)) return vec3(.40 + .16 * fbm(p.xz * 3.), 0., 60.);
  if (material == int(NOTES)) return notePaint(onTableMoney(p), n);
  if (material == int(STRING)) return stringPaint(p);
  if (material == int(CARD)) return ticketPaint(onTableTickets(p), n);
  return casketPaint(material, p);
}`;

export default { view, code: CODE, prints: { noteTexture: banknote, ticketTexture: railwayTickets } };

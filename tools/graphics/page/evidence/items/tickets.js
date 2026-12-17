// Два билета на столе.
import { TABLETOP } from '../things/tabletop.js';
import { TICKETS, railwayTickets } from '../things/tickets.js';
import view from './tickets.json' with { type: 'json' };

const CODE = `${TICKETS}${TABLETOP}
vec2 thing(vec3 p) { return tickets(p); }

vec3 surface(int material, vec3 p, vec3 n) {
  if (material == int(FLOOR)) return tabletop(p);
  return ticketPaint(p, n);
}`;

export default { view, code: CODE, prints: { ticketTexture: railwayTickets } };

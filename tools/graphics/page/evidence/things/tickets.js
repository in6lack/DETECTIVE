// Два железнодорожных билета: геометрия, краска и печать.
import { SANS, TYPED, makeCanvas } from '../../kit.js';

const BLACK = '#111';

export const TICKETS = `
uniform sampler2D ticketTexture;
const float CARD = 8.;

// Два билета внахлёст; где лежит каждый, знает и краска (surface).
vec3 underTicket(vec3 p) { p.xz *= rot(.18); return p; }
vec3 overTicket(vec3 p) { p -= vec3(.34, .065, .26); p.xz *= rot(-.32); return p; }
vec2 tickets(vec3 p) {
  vec2 d = vec2(box(underTicket(p) - vec3(0, .022, 0), vec3(.60, .018, .32), .012), CARD);
  return nearest(d, vec2(box(overTicket(p), vec3(.60, .018, .32), .012), CARD));
}
vec3 ticketPaint(vec3 c, vec3 n) {
  bool over = c.y > .045;
  vec2 q = over ? overTicket(c).xz : underTicket(c).xz;
  vec2 uv = (q / vec2(1.20, .64) + .5) * vec2(1., .5) + vec2(0., over ? .5 : 0.);
  return vec3(.9 * (n.y > .8 ? texture(ticketTexture, uv).r : 1.), 0., 30.);
}`;

/** Два картонных билета, один под другим. */
export function railwayTickets() {
  const height = 546;
  return makeCanvas(1024, 2 * height, (g) => {
    ['0417', '0418'].forEach((number, i) => {
      const y = i * height;
      g.fillStyle = '#e8e8e8';
      g.fillRect(0, y, 1024, height);
      g.fillStyle = BLACK;
      g.textAlign = 'center';
      g.font = `66px "${TYPED}"`;
      g.fillText('SOUTHERN RAILWAY', 512, y + 110);
      g.font = `600 78px "${SANS}"`;
      g.fillText('MORNING TRAIN', 512, y + 250);
      g.font = `52px "${TYPED}"`;
      g.fillText('THIRD CLASS · SINGLE', 512, y + 350);
      g.font = `600 84px "${SANS}"`;
      g.fillText(number, 160, y + 490);
      g.fillText(number, 864, y + 490);
      g.fillRect(40, y + 148, 944, 6);
      g.fillRect(40, y + 392, 944, 6);
    });
  });
}

// Что напечатано на вещах: банкнота и железнодорожные билеты.
import { DISPLAY, HAND, SANS, TYPED, makeCanvas } from '../kit.js';

const BLACK = '#111';

/** Белая пятифунтовая: чёрная печать с одной стороны. */
export function banknote() {
  return makeCanvas(1024, 640, (g) => {
    g.fillStyle = '#fff';
    g.fillRect(0, 0, 1024, 640);
    g.fillStyle = g.strokeStyle = BLACK;
    g.font = `74px "${TYPED}"`;
    g.fillText('Five Pounds', 300, 250);
    g.font = `96px "${DISPLAY}"`;
    g.fillText('£5', 70, 140);
    g.fillText('£5', 840, 590);
    g.font = `34px "${HAND}"`;
    g.fillText('I promise to pay the bearer on demand', 190, 350);
    g.fillText('the sum of five pounds', 330, 410);
    g.font = `600 120px "${DISPLAY}"`;
    g.fillText('Five', 70, 580);
    g.lineWidth = 5;
    g.strokeRect(26, 26, 972, 588);
    g.lineWidth = 2;
    g.strokeRect(38, 38, 948, 564);
  });
}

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

// Секундомер таймера загадки (docs/TZ/shorts.md, «Таймер»): серый сектор оставшегося времени тает по кругу, стрелка
// идёт за ним, в середине — целые секунды, что остались. Рисунок — вариант Б пробы 14.12.2026, выбор владельца; размеры
// пробы даны при радиусе 122 и масштабируются под radius_px.
import { SANS } from '../kit.js';

/** @import { Event, Stopwatch } from '../types.js' */

const PROBE = 122; // радиус циферблата пробы: все размеры ниже — при нём
const TICKS = 10;

/**
 * Сколько осталось на кадре frame плана: доля всего отсчёта и целые секунды — от полного числа в первом кадре до
 * единицы в последней секунде. Вне события — null.
 * @param {number} frame
 * @param {Pick<Event, 'start' | 'end'>} event
 * @param {number} fps
 * @returns {{ left: number, digit: number } | null}
 */
export function countdown(frame, event, fps) {
  if (frame < event.start || frame >= event.end) return null;
  const rest = event.end - frame;
  return { left: rest / (event.end - event.start), digit: Math.ceil(rest / fps - 1e-9) };
}

/**
 * Где секундомер на кадре вместе со штрихом корпуса и головкой: слева, сверху, справа, снизу.
 * @param {Stopwatch} look
 * @param {[number, number]} frameSize
 * @returns {[number, number, number, number]}
 */
export function stopwatchBox(look, frameSize) {
  const k = look.radius_px / PROBE;
  const [cx, cy] = [look.at[0] * frameSize[0], look.at[1] * frameSize[1]];
  const side = look.radius_px + 5 * k; // полтолщины корпуса
  return [cx - side, cy - look.radius_px - 34 * k - 3 * k, cx + side, cy + side]; // сверху — головка с полуштрихом
}

/**
 * @param {CanvasRenderingContext2D} g
 * @param {Stopwatch} look
 * @param {[number, number]} frameSize ширина и высота кадра
 * @param {{ left: number, digit: number }} state
 */
export function drawStopwatch(g, look, frameSize, state) {
  const k = look.radius_px / PROBE;
  const [cx, cy] = [look.at[0] * frameSize[0], look.at[1] * frameSize[1]];
  const r = look.radius_px;
  const face = r - 14 * k;
  const top = -Math.PI / 2;
  const hand = top + 2 * Math.PI * (1 - state.left);
  g.save();
  g.lineCap = 'butt';
  g.strokeStyle = look.ink;
  // головка
  g.fillStyle = look.paper;
  g.lineWidth = 6 * k;
  g.fillRect(cx - 18 * k, cy - r - 34 * k, 36 * k, 26 * k);
  g.strokeRect(cx - 18 * k, cy - r - 34 * k, 36 * k, 26 * k);
  // корпус
  g.beginPath();
  g.arc(cx, cy, r, 0, 2 * Math.PI);
  g.fill();
  g.lineWidth = 10 * k;
  g.stroke();
  // оставшееся время — сектор от стрелки по ходу часов до двенадцати
  g.fillStyle = look.grey;
  g.beginPath();
  g.moveTo(cx, cy);
  g.arc(cx, cy, face, hand, top + 2 * Math.PI);
  g.closePath();
  g.fill();
  // деления
  g.lineWidth = 6 * k;
  g.beginPath();
  for (let i = 0; i < TICKS; i++) {
    const a = top + (i * 2 * Math.PI) / TICKS;
    g.moveTo(cx + face * Math.cos(a), cy + face * Math.sin(a));
    g.lineTo(cx + (r - 34 * k) * Math.cos(a), cy + (r - 34 * k) * Math.sin(a));
  }
  g.stroke();
  // стрелка
  g.lineWidth = 8 * k;
  g.lineCap = 'round';
  g.beginPath();
  g.moveTo(cx, cy);
  g.lineTo(cx + face * Math.cos(hand), cy + face * Math.sin(hand));
  g.stroke();
  // середина с цифрой
  g.fillStyle = look.paper;
  g.lineWidth = 5 * k;
  g.beginPath();
  g.arc(cx, cy, 44 * k, 0, 2 * Math.PI);
  g.fill();
  g.stroke();
  g.fillStyle = look.ink;
  g.font = `600 ${62 * k}px ${SANS}`;
  g.textAlign = 'center';
  g.textBaseline = 'alphabetic';
  g.fillText(String(state.digit), cx, cy + 22 * k);
  g.restore();
}

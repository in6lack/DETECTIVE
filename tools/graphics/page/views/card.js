// Карточка черновика: что будет на месте того, что ещё не нарисовано.
import { H, W } from '../kit.js';

/** @import { CardView, Draw } from '../types.js' */

const FONT = '"Segoe UI", sans-serif';
const ROOM = 1500;
const LEFT = (W - ROOM) / 2;
const TOP = 240;
const COLORS = { back: '#2b2722', edge: '#6d6354', heading: '#a5987f', about: '#f1e8d6', must: '#b9c9a3', never: '#d7a89c' };

/**
 * @param {CardView} view
 * @returns {Promise<Draw>}
 */
export async function open(view) {
  return (g) => {
    g.fillStyle = COLORS.back;
    g.fillRect(0, 0, W, H);
    g.strokeStyle = COLORS.edge;
    g.lineWidth = 4;
    g.setLineDash([24, 16]);
    g.strokeRect(60, 60, W - 120, H - 120);
    let y = TOP;
    /** @type {(text: string, size: number, color: string) => void} */
    const write = (text, size, color) => {
      g.font = `${size}px ${FONT}`;
      g.fillStyle = color;
      for (const line of wrap(text, ROOM, (part) => g.measureText(part).width)) {
        g.fillText(line, LEFT, y);
        y += size * 1.35;
      }
      y += 30;
    };
    write(view.heading.toUpperCase(), 34, COLORS.heading);
    write(view.about, 58, COLORS.about);
    if (view.must.length) write(`Обязано быть: ${view.must.join('; ')}`, 34, COLORS.must);
    if (view.never.length) write(`Быть не может: ${view.never.join('; ')}`, 34, COLORS.never);
  };
}

/**
 * Текст по строкам не шире room.
 * @param {string} text
 * @param {number} room
 * @param {(text: string) => number} measure
 */
export function wrap(text, room, measure) {
  /** @type {string[]} */
  const lines = [];
  for (const word of text.split(/\s+/)) {
    const longer = lines.length ? `${lines[lines.length - 1]} ${word}` : word;
    if (lines.length && measure(longer) <= room) lines[lines.length - 1] = longer;
    else lines.push(word);
  }
  return lines;
}

// Строки друг под другом: опись, лист, документ, хронология.

/**
 * Линии строк: сверху вниз, а когда их много — теснее, но не теснее least: дальше строки налезают друг на друга.
 * @param {number} count
 * @param {{ top: number, bottom: number, step: number, least: number }} place
 */
export function column(count, { top, bottom, step, least }) {
  const tight = count > 1 ? Math.min(step, (bottom - top) / (count - 1)) : 0;
  if (count > 1 && tight < least) throw new Error(`строк ${count}, а помещается ${Math.floor((bottom - top) / least) + 1}`);
  return Array.from({ length: count }, (_, i) => top + i * tight);
}

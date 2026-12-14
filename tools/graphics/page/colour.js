// Смешение красок страницы загадки: тон полосы сводки, рубрика, темнеющая на её бумаге.

/**
 * Смесь двух красок: доля share краски ink поверх paper.
 * @param {string} ink
 * @param {string} paper
 * @param {number} share
 */
export function tone(ink, paper, share) {
  const [a, b] = [hex(ink), hex(paper)];
  const mixed = b.map((c, i) => Math.round(c + (a[i] - c) * share));
  return `rgb(${mixed.join(', ')})`;
}

/** @param {string} colour */
function hex(colour) {
  const n = Number.parseInt(colour.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}


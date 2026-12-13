// Общее для видов: кадр, движение, случайность, холсты, картинки и шрифты.

// Кадр в точках: серия — 1920 × 1080, загадка — 1080 × 1920. Задаёт задание при открытии плана (setFrame), один раз на
// страницу: часть модулей берёт размер кадра при загрузке.
export let W = 1920;
export let H = 1080;
let framed = false;

/**
 * Задать кадр страницы. Другой кадр на той же странице — ошибка: модули, загруженные под прежний, рисовали бы мимо.
 * @param {number} width
 * @param {number} height
 */
export function setFrame(width, height) {
  if (framed && (width !== W || height !== H))
    throw new Error(`страница рисует кадр ${W}×${H}, а план — ${width}×${height}: один формат на страницу`);
  W = width;
  H = height;
  framed = true;
}
export const INK = '#17120d';
export const RED = '#b3121d';
export const GRAPHITE = '#3b3732';

export const HAND = 'Cedarville Cursive';
export const DISPLAY = 'Limelight';
export const SANS = 'Oswald';
export const TYPED = 'Special Elite';
export const LEDGER = 'Caveat'; // карандаш Джимми
export const SCHOOL = 'Dancing Script'; // прописи Хейла
export const PRINT = 'IM Fell English'; // печатная книга
/** Шрифт каждой руки. @type {Record<'kira' | 'jimmy' | 'hale' | 'typed' | 'print', string>} */
export const HANDS = { kira: HAND, jimmy: LEDGER, hale: SCHOOL, typed: TYPED, print: PRINT };
/** @type {[string, string, number][]} */
const FONTS = [
  [HAND, 'cedarville-cursive', 400],
  [DISPLAY, 'limelight', 400],
  [SANS, 'oswald', 600],
  [TYPED, 'special-elite', 400],
  [LEDGER, 'caveat', 400],
  [SCHOOL, 'dancing-script', 400],
  [PRINT, 'im-fell-english', 400],
];

/** @param {number} x */
export const clamp = (x, low = 0, high = 1) => Math.max(low, Math.min(high, x));

/** @type {(a: number, b: number, k: number) => number} */
export const lerp = (a, b, k) => a + (b - a) * k;

/**
 * Какая доля отрезка от a до b пройдена к x.
 * @type {(x: number, a: number, b: number) => number}
 */
export const passed = (x, a, b) => (b > a ? clamp((x - a) / (b - a)) : Number(x >= a));

/** @typedef {(text: string, size: number) => number} Measure */

/**
 * Мерило надписей шрифтом font: ширина текста при кегле size.
 * @param {string} font
 * @returns {Measure}
 */
export function measurer(font) {
  const g = /** @type {CanvasRenderingContext2D} */ (makeCanvas(1, 1).getContext('2d'));
  return (text, size) => {
    g.font = `${size}px "${font}"`;
    return g.measureText(text).width;
  };
}

/**
 * Кегль, с которым надпись помещается в ширину: не крупнее size и не мельче smallest — иначе ошибка.
 * @param {string} text
 * @param {number} width
 * @param {number} size
 * @param {number} smallest
 * @param {Measure} measure
 */
export function fit(text, width, size, smallest, measure) {
  const fits = Math.min(size, (size * width) / measure(text, size));
  if (fits < smallest) throw new Error(`надпись «${text}» помещается только кеглем ${fits.toFixed(0)}, мельче ${smallest}`);
  return fits;
}

/** @param {number} k */
export const smooth = (k) => k * k * (3 - 2 * k);

/** @param {number} k */
export const easeOut = (k) => 1 - (1 - k) ** 3;

/**
 * Случайные числа от 0 до 1: у одного семени — всегда одни и те же.
 * @param {number} seed
 */
export function random(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * @param {number} width
 * @param {number} height
 * @param {(g: CanvasRenderingContext2D) => void} [paint]
 */
export function makeCanvas(width, height, paint) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  if (paint) paint(/** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d')));
  return canvas;
}

/** @param {string | URL} url */
export async function loadImage(url) {
  const image = new Image();
  image.src = String(url);
  await image.decode().catch(() => {
    throw new Error(`картинка не открылась: ${url}`);
  });
  return image;
}

/** @type {Promise<void> | undefined} */
let fonts;

export function loadFonts() {
  fonts ??= Promise.all(
    FONTS.map(async ([family, name, weight]) => {
      const file = `../node_modules/@fontsource/${name}/files/${name}-latin-${weight}-normal.woff2`;
      const font = new FontFace(family, `url(${new URL(file, import.meta.url)})`, { weight: String(weight) });
      document.fonts.add(await font.load());
    }),
  ).then(() => undefined);
  return fonts;
}

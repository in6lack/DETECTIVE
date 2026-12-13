// Страница отрисовщика: открывает вид плана и рисует его кадры. Виды рисуют в точках кадра W × H — это кадр задания.
import { H, W, loadFonts, setFrame } from './kit.js';

/** @import { AnyView, Draw, Frame } from './types.js' */

const canvas = /** @type {HTMLCanvasElement} */ (document.getElementById('frame'));
const context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
/** @type {Draw} */
let draw = () => {};
let quality = 1;

window.film = {
  gpu() {
    const gl = document.createElement('canvas').getContext('webgl2');
    const info = gl?.getExtension('WEBGL_debug_renderer_info');
    return gl && info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : '';
  },

  /**
   * @param {AnyView} view
   * @param {Frame} frame
   */
  async open(view, frame) {
    setFrame(frame.width, frame.height); // раньше вида: его модули берут размер кадра при загрузке
    await loadFonts();
    canvas.width = frame.width;
    canvas.height = frame.height;
    quality = frame.quality;
    const module = await import(`./views/${view.kind}.js`);
    draw = await module.open(view, frame.fps);
  },

  still(number) {
    context.reset();
    context.scale(canvas.width / W, canvas.height / H);
    draw(context, number);
    return canvas.toDataURL('image/jpeg', quality);
  },
};

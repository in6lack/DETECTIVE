// Видеокарта может отпасть посреди серии: драйвер перезапустился, память кончилась. Страница при этом жива и отдаёт
// кадры без того, что рисовала видеокарта, — пустое лицо или бумагу вместо улики. Поэтому холсты WebGL страницы на учёте,
// и кадр, нарисованный после потери, не принимается.

/**
 * Взять на учёт холсты WebGL страницы; выполняется на ней раньше её модулей.
 * @param {{ getContext: (...args: any[]) => any }} [proto]
 * @param {{ lostGl?: () => boolean }} [on]
 */
export function watchGl(proto = HTMLCanvasElement.prototype, on = window) {
  /** @type {Set<WebGL2RenderingContext>} */
  const opened = new Set();
  const getContext = proto.getContext;
  proto.getContext = function (...args) {
    const context = getContext.apply(this, args);
    if (context && String(args[0]).startsWith('webgl')) opened.add(context);
    return context;
  };
  on.lostGl = () => [...opened].some((context) => context.isContextLost());
}
